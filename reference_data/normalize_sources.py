#!/usr/bin/env python3
"""Flatten downloaded source files into FieldProof's external-reference schema.

Original files are never altered. Output is a reference-data layer, NOT the
project observations.csv file: external records must not be mistaken for
first-hand project survey observations.

Sources whose manifest entry names a ``normalizer`` registered in
``reference_data/adapters/`` are mapped by that adapter; everything else uses
the generic common-field mapping in ``adapters/common.py``.
"""
from __future__ import annotations
import argparse, csv, io, json, os, subprocess, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from adapters.common import (  # noqa: E402
    FIELDS, ALIASES, norm_key, pick, maybe_float, transform_xy,
    bng_to_wgs84, grid_reference_to_coordinates, source_meta, make_row,
    read_delimited_rows,
)


def resolve_data_dir(cli_value=None):
    """Mutable data root: --data-dir > FIELDPROOF_REFERENCE_DATA_DIR > pack dir."""
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


RAW = HERE / "raw"
OUT = HERE / "normalized"

# normalizer name -> adapter map_row(src, raw, source_file, source_row,
# geometry, data_dir). Loaded lazily so a missing optional dependency in one
# adapter cannot break the whole pipeline.
def _adapter_registry():
    reg = {}
    try:
        from adapters import (arg_record_pool, bto,
                              natural_england_water_vole_risk_zones,
                              ptes_dormouse, ptes_water_vole, ukbms)
        reg.update({
            "ukbms": ukbms.map_row,
            "bto": bto.map_row,
            "arg_record_pool": arg_record_pool.map_row,
            "ptes_dormouse": ptes_dormouse.map_row,
            "ptes_water_vole": ptes_water_vole.map_row,
            "natural_england_water_vole_risk_zones":
                natural_england_water_vole_risk_zones.map_row,
        })
    except Exception as exc:  # pragma: no cover - defensive
        print(f"WARN: source adapters unavailable: {exc}", file=sys.stderr)
    return reg


# Backwards-compatible aliases for anything importing the old private helpers.
read_csv_rows = read_delimited_rows


def iter_excel_rows(path, filename=""):
    """Yield worksheet rows; supports XLSX via optional openpyxl and XLS via xlrd."""
    suffix = Path(filename or path).suffix.lower()
    if suffix == ".xlsx":
        try:
            from openpyxl import load_workbook
            source = path if isinstance(path, (str, Path)) else io.BytesIO(path)
            wb = load_workbook(source, read_only=True, data_only=True)
            for ws in wb.worksheets:
                values = ws.iter_rows(values_only=True)
                headers = next(values, None)
                if not headers:
                    continue
                names = [str(v).strip() if v is not None else "" for v in headers]
                for row in values:
                    if not any(v is not None for v in row):
                        continue
                    yield {names[i]: (row[i] if i < len(row) else None) for i in range(len(names)) if names[i]}
            wb.close()
        except ImportError:
            print("WARN: skipping XLSX; install optional dependency openpyxl (see requirements-optional.txt)")
        except Exception as exc:
            print(f"WARN: could not parse XLSX {filename or path}: {exc}")
    elif suffix == ".xls":
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=path.read_bytes() if isinstance(path, Path) else path)
            for sheet in book.sheets():
                if sheet.nrows < 1:
                    continue
                names = [str(v).strip() for v in sheet.row_values(0)]
                for row_idx in range(1, sheet.nrows):
                    vals = sheet.row_values(row_idx)
                    if not any(v not in (None, "") for v in vals):
                        continue
                    yield {names[i]: vals[i] for i in range(min(len(names), len(vals))) if names[i]}
        except ImportError:
            print("WARN: skipping XLS; install optional dependency xlrd (see requirements-optional.txt)")
        except Exception as exc:
            print(f"WARN: could not parse XLS {filename or path}: {exc}")


def iter_source_files(src):
    source_dir = RAW / src["id"]
    if not source_dir.exists():
        return
    for path in source_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() == ".csv":
            for i, row in enumerate(read_csv_rows(path), start=2):
                yield path, row, i, None
        elif path.is_file() and path.suffix.lower() == ".geojson":
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                features = obj.get("features", []) if isinstance(obj, dict) else []
                for i, feature in enumerate(features, start=1):
                    yield path, (feature.get("properties") or {}), i, feature.get("geometry")
            except Exception as exc:
                print(f"WARN: could not parse {path}: {exc}")
        elif path.is_file() and path.suffix.lower() in (".xlsx", ".xls"):
            for i, row in enumerate(iter_excel_rows(path, path.name), start=2):
                yield path, row, i, None
        elif path.is_file() and path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as z:
                    for member in z.namelist():
                        low = member.lower()
                        if low.endswith(".csv"):
                            with z.open(member) as rawf:
                                tf = io.TextIOWrapper(rawf, encoding="utf-8-sig", errors="replace", newline="")
                                sample = tf.read(8192); tf.seek(0)
                                try:
                                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                                except Exception:
                                    dialect = csv.excel
                                for i, row in enumerate(csv.DictReader(tf, dialect=dialect), start=2):
                                    yield f"{path.name}!{member}", row, i, None
                        elif low.endswith("occurrence.txt"):
                            with z.open(member) as rawf:
                                tf = io.TextIOWrapper(rawf, encoding="utf-8-sig", errors="replace", newline="")
                                for i, row in enumerate(csv.DictReader(tf, delimiter="\t"), start=2):
                                    yield f"{path.name}!{member}", row, i, None
                        elif low.endswith(".xlsx") or low.endswith(".xls"):
                            for i, row in enumerate(iter_excel_rows(z.read(member), member), start=2):
                                yield f"{path.name}!{member}", row, i, None
                        elif low.endswith(".geojson") or low.endswith(".json"):
                            try:
                                obj = json.loads(z.read(member).decode("utf-8-sig"))
                                if isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
                                    for i, feature in enumerate(obj.get("features", []), start=1):
                                        yield f"{path.name}!{member}", (feature.get("properties") or {}), i, feature.get("geometry")
                            except Exception as exc:
                                print(f"WARN: {path}!{member}: {exc}")
            except zipfile.BadZipFile:
                print(f"WARN: invalid ZIP archive: {path}")


def reservoir_sample(items, k):
    """Uniform random sample of up to k items (reservoir sampling, fixed seed)."""
    import random
    rng = random.Random(42)
    res = []; n = 0
    for it in items:
        n += 1
        if len(res) < k:
            res.append(it)
        else:
            j = rng.randrange(n)
            if j < k:
                res[j] = it
    return res, n


def iter_nbn_adapter_rows(src):
    """Read API-downloaded occurrence CSVs into the common schema.

    ``nbn_occurrence_api`` sources read ``nbn_atlas_occurrences.csv``;
    ``gbif_occurrence_search`` sources read ``<source_id>_occurrences.csv``
    produced by ``download_gbif_occurrences.py``.
    """
    if src.get("normalizer") == "nbn_occurrence_api":
        path = OUT / f"{src['id']}_occurrences.csv"
        if not path.exists() and src["id"] == "nbn_atlas_nearby_occurrence_api":
            path = OUT / "nbn_atlas_occurrences.csv"
    else:
        path = OUT / f"{src['id']}_occurrences.csv"
    if not path.exists():
        return
    meta = source_meta(src)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            out = {k: "" for k in FIELDS}
            out.update(meta)
            for key in ("record_id", "source_id", "source_record_id", "source_provider", "dataset_title", "record_kind", "taxon_group", "scientific_name", "common_name", "event_date", "occurrence_status", "basis_of_record", "verification_status", "latitude", "longitude", "coordinate_uncertainty_m", "licence", "licence_url", "attribution", "dataset_url", "record_url", "retrieved_at", "raw_properties_json", "commercial_use_allowed", "commercial_use_provenance", "not_project_survey_evidence"):
                if row.get(key) not in (None, ""):
                    out[key] = row[key]
            out["is_preview_record"] = False
            out["source_file"] = f"normalized/{path.name}"
            out["source_row"] = i
            out["data_limitations"] = "Location-bounded NBN Atlas API search; review individual record and dataset licences, source verification, precision and provider caveats. Not project survey evidence."
            yield out


def _relative_source_file(path, data_dir):
    if isinstance(path, Path):
        try:
            return str(path.relative_to(data_dir))
        except ValueError:
            return str(path)
    return str(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", action="append", default=[], help="Only normalize these source ids; repeatable.")
    p.add_argument("--max-rows-per-source", type=int, default=None,
                   help="Cap normalised rows per source via uniform random sampling "
                        "(default: FIELDPROOF_MAX_ROWS_PER_SOURCE env or unlimited).")
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root for raw/, normalized/, reports/ "
                        "(default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    args = p.parse_args()
    global RAW, OUT
    data_dir = resolve_data_dir(args.data_dir)
    RAW = data_dir / "raw"; OUT = data_dir / "normalized"
    max_rows = args.max_rows_per_source
    if max_rows is None:
        env = os.getenv("FIELDPROOF_MAX_ROWS_PER_SOURCE")
        max_rows = int(env) if env else None
    if max_rows is not None and max_rows < 1:
        p.error("--max-rows-per-source must be >= 1")
    registry = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))["sources"]
    selected = [s for s in registry if not args.source or s["id"] in args.source]
    adapters = _adapter_registry()
    OUT.mkdir(parents=True, exist_ok=True)
    (data_dir / "reports").mkdir(parents=True, exist_ok=True)
    outpath = OUT / "reference_records.csv"
    total = 0; per_source = {}
    preview_path = OUT / "reference_records_preview.csv"
    preview_rows = []
    if preview_path.exists():
        with preview_path.open("r", encoding="utf-8-sig", newline="") as pf:
            preview_rows = list(csv.DictReader(pf))
    with outpath.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore"); writer.writeheader()
        for src in selected:
            source_dir = RAW / src["id"]
            has_manual_files = source_dir.exists() and any(p.is_file() for p in source_dir.rglob("*"))
            normalizer = src.get("normalizer")
            if normalizer in ("manual_request", "manual_import") and not has_manual_files:
                per_source[src["id"]] = {"rows": 0, "status": src.get("access_status") or "manual_or_controlled_access"}
                continue
            adapter = adapters.get(normalizer)
            count = 0; seen = None
            if normalizer in ("nbn_occurrence_api", "gbif_occurrence_search"):
                for normalized_row in iter_nbn_adapter_rows(src) or []:
                    writer.writerow(normalized_row)
                    count += 1; total += 1
            else:
                source_max_rows = src.get(
                    "max_rows_per_source", max_rows
                )
                if source_max_rows is not None:
                    sampled, seen = reservoir_sample(
                        iter_source_files(src), int(source_max_rows)
                    )
                    stream = iter(sampled)
                else:
                    seen = None
                    stream = iter_source_files(src)
                for path, row, i, geometry in stream:
                    source_file = _relative_source_file(path, data_dir)
                    if adapter:
                        results = adapter(src, row, source_file, i, geometry, data_dir)
                        if results is None:
                            continue
                        if isinstance(results, dict):
                            results = [results]
                        for rec in results:
                            writer.writerow(rec)
                            count += 1; total += 1
                    else:
                        writer.writerow(make_row(src, row, source_file, i, None, geometry, data_dir=data_dir))
                        count += 1; total += 1
            if count:
                entry = {"rows": count, "status": "downloaded_source_rows"}
                if seen is not None:
                    entry["source_rows_seen"] = seen
                    entry["rows_capped"] = seen > count
                per_source[src["id"]] = entry
            else:
                fallback = [r for r in preview_rows if r.get("source_id") == src["id"]]
                for r in fallback:
                    out = {k: r.get(k, "") for k in FIELDS}
                    out["not_project_survey_evidence"] = "true"
                    out["is_preview_record"] = "true"
                    writer.writerow(out)
                    count += 1; total += 1
                if count:
                    per_source[src["id"]] = {"rows": count, "status": "official_preview_only"}
                else:
                    per_source[src["id"]] = {"rows": 0,
                                             "status": src.get("access_status") or "no_local_data"}
    enrich_note = "source-specific enrichment not run"
    enrich_script = HERE / "enrich_normalized.py"
    if enrich_script.exists() and total:
        proc = subprocess.run([sys.executable, str(enrich_script), "--data-dir", str(data_dir)], capture_output=True, text=True)
        if proc.returncode == 0:
            enrich_note = "source-specific field enrichment applied (taxon-key joins, source CRS columns, sample joins, 1km grid centroids)"
        else:
            enrich_note = f"source-specific enrichment failed: {proc.stderr.strip()[:200]}"
            print(f"WARN: enrichment failed: {proc.stderr.strip()[:300]}", file=sys.stderr)
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "output": str(outpath.relative_to(data_dir)), "rows": total, "rows_by_source": per_source, "enrichment": enrich_note, "notes": ["This is a best-effort common-field mapping; original source files and raw_properties_json must be retained.", "A blank verification_status means the source file did not map a verification field; it must not be interpreted as verified.", "This file contains external reference data, not project-collected survey evidence.", "is_preview_record=true means the row was extracted only from a limited public preview, not the complete dataset.", "Source-specific joins, units, sampling protocols and CRS definitions must be checked before scientific analysis."]}
    (data_dir / "reports" / "normalization_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
