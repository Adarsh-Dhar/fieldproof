#!/usr/bin/env python3
"""Validate the FieldProof biodiversity reference-data pack and refresh reports."""
from __future__ import annotations
import argparse, csv, json, os, sqlite3
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
OPEN_ACCESS = {"open_download", "open_download_with_attribution"}


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _preview_row_count(data_dir: Path) -> int:
    path = data_dir / "normalized" / "reference_records_preview.csv"
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return max(0, sum(1 for _ in csv.DictReader(f)))


def _acquisition_status(data_dir: Path, sources: list[dict], csv_rows: int,
                        db_records: int, preview_records: int) -> dict:
    download_report = _read_json(data_dir / "reports" / "download_report.json", {})
    normalization_report = _read_json(data_dir / "reports" / "normalization_report.json", {})
    results = download_report.get("results", [])
    by_source = {r.get("source_id"): r for r in results if isinstance(r, dict)}
    open_sources = [s for s in sources if s.get("access") in OPEN_ACCESS]
    open_ids = {s["id"] for s in open_sources}
    downloaded_ids = {sid for sid, r in by_source.items()
                      if r.get("status") in ("downloaded", "already_present")}
    failed = [r for r in results if r.get("status") == "failed"]
    missing_open = sorted(open_ids - downloaded_ids)
    rows_by_source = normalization_report.get("rows_by_source", {})
    capped = sorted(sid for sid, entry in rows_by_source.items()
                    if isinstance(entry, dict) and entry.get("rows_capped"))
    manual = sorted(s["id"] for s in sources
                    if s.get("access") not in OPEN_ACCESS
                    and not rows_by_source.get(s["id"], {}).get("rows"))
    all_open_downloaded = not missing_open and not failed
    all_open_rows_complete = all(
        not rows_by_source.get(sid, {}).get("rows_capped") for sid in open_ids)
    complete_bulk = bool(open_ids) and all_open_downloaded and all_open_rows_complete
    if db_records == 0:
        status = "starter_pack_no_imported_records"
    elif complete_bulk:
        status = "open_bulk_reference_data_imported"
    else:
        status = "partial_bulk_reference_data_imported"
    return {
        "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registered_source_count": len(sources),
        "direct_open_download_source_count": len(open_sources),
        "restricted_or_request_or_api_source_count": len(sources) - len(open_sources),
        "download_report_created_at": download_report.get("created_at"),
        "downloaded_source_count": len(downloaded_ids),
        "failed_downloads": failed,
        "missing_open_downloads": missing_open,
        "normalization_report_created_at": normalization_report.get("created_at"),
        "normalized_csv_rows": csv_rows,
        "normalization_report_rows": normalization_report.get("rows"),
        "database_records": db_records,
        "preview_records_in_database": preview_records,
        "bundled_real_source_rows": _preview_row_count(data_dir),
        "sampled_source_ids": capped,
        "manual_or_controlled_source_ids": manual,
        "complete_publisher_bulk_files_downloaded": complete_bulk,
        "external_records_are_project_survey_evidence": False,
        "reason": (
            "Open publisher downloads were imported with documented sampling/manual-access gaps. "
            if status == "partial_bulk_reference_data_imported" else
            "No imported reference records are present yet. " if db_records == 0 else
            "All registered open-download sources were downloaded and imported without row caps. "
        ) + "Controlled-access and per-record-licence sources still require provider approval.",
        "how_to_complete": (
            "Run reference_data/bootstrap_reference_data.py with the project latitude/longitude "
            "for the optional bounded NBN Atlas adapter, or run download_sources.py --all-open, "
            "download_nbn_occurrences.py, normalize_sources.py and import_into_sqlite.py --replace. "
            "For account/request-gated sources see reference_data/manual_imports/README.md and "
            "download_gbif_dataset.py / download_zenodo_record.py."
        ),
        "notes": [
            "Several EA archives are sampled with --max-rows-per-source; see normalization_report.json rows_by_source.",
            "UKBMS occurrence archive returned HTTP 403 in the recorded download attempt.",
            "BTO, ARG UK and PTES datasets require account, request or controlled access.",
            "External reference rows are not project-collected survey evidence."
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root (default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    p.add_argument("--db", type=Path, default=None,
                   help="Reference SQLite path (default: FIELDPROOF_REFERENCE_DB or <data-dir>/fieldproof_reference_data.sqlite)")
    args = p.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    manifest_path = data_dir / "sources.json"
    if not manifest_path.is_file():
        manifest_path = HERE / "sources.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources = manifest["sources"]
    ids = [s["id"] for s in sources]
    assert len(ids) == len(set(ids)), "Duplicate source IDs"
    assert len(sources) >= 1, "No sources registered"

    records_path = data_dir / "normalized" / "reference_records.csv"
    assert records_path.exists(), "Normalized CSV missing"
    csv.field_size_limit(100_000_000)
    known = set(ids)
    records_seen = 0
    duplicate_ids = 0
    seen_ids = set()
    with records_path.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            records_seen += 1
            rid = r.get("record_id", "")
            if rid in seen_ids:
                duplicate_ids += 1
            seen_ids.add(rid)
            assert r["source_id"] in known, f"Unknown source ID: {r['source_id']}"
            assert r["not_project_survey_evidence"].lower() in ("true", "1", "yes"), f"Project evidence flag missing: {rid}"
            for col, lo, hi in (("latitude", -90, 90), ("longitude", -180, 180)):
                if r.get(col):
                    v = float(r[col])
                    assert lo <= v <= hi, f"Invalid {col} on {rid}"
    assert duplicate_ids == 0, f"Duplicate normalized record_id values: {duplicate_ids}"

    db = args.db or Path(os.getenv(
        "FIELDPROOF_REFERENCE_DB", str(data_dir / "fieldproof_reference_data.sqlite")))
    assert db.exists(), "SQLite file missing; run import_into_sqlite.py"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        source_count = conn.execute("SELECT COUNT(*) FROM external_reference_datasets").fetchone()[0]
        record_count = conn.execute("SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
        unsafe_count = conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE not_project_survey_evidence<>1").fetchone()[0]
        preview_count = conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE is_preview_record=1").fetchone()[0]
    finally:
        conn.close()
    assert source_count == len(sources), f"Database has {source_count} source rows; expected {len(sources)}"
    assert record_count == records_seen, f"Database has {record_count} records; normalized CSV has {records_seen}"
    assert unsafe_count == 0, "Found external reference data incorrectly tagged as project evidence"

    result = {
        "status": "passed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registered_sources": source_count,
        "normalized_csv_rows": records_seen,
        "normalized_records": record_count,
        "database_records": record_count,
        "preview_records": preview_count,
        "project_survey_evidence_misclassified": unsafe_count,
        "note": "Validation compares the normalized CSV row count with the SQLite record count and checks source IDs, coordinates and evidence flags.",
    }
    reports_dir = data_dir / "reports"
    _write_json(reports_dir / "validation_report.json", result)
    _write_json(reports_dir / "data_acquisition_status.json",
                _acquisition_status(data_dir, sources, records_seen, record_count, preview_count))
    # Per-source access ledger: distinguishes 'download unavailable' from
    # 'awaiting provider permission' so dashboards report states honestly.
    norm_report = _read_json(data_dir / "reports" / "normalization_report.json", {})
    rows_by_source = norm_report.get("rows_by_source", {})
    ledger = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": [{
            "source_id": s["id"],
            "access": s.get("access"),
            "access_status": s.get("access_status"),
            "download_status": ("imported" if rows_by_source.get(s["id"], {}).get("rows")
                                else ("open_download_pending" if s.get("access") in OPEN_ACCESS
                                      and not s.get("download_via")
                                      else ("scripted_download_pending" if s.get("download_via")
                                            else ("credentials_required" if s.get("access") == "authenticated_download"
                                                  else "awaiting_permission_or_manual_import")))),
            "permission_status": ("approved" if s.get("permission_status") == "approved"
                                  or s.get("access_status") == "imported"
                                  else ("not_required" if not s.get("requires_permission")
                                        else "pending")),
            "commercial_use_allowed": s.get("commercial_use_allowed"),
            "sensitive_location_policy": s.get("sensitive_location_policy"),
            "normalized_rows": rows_by_source.get(s["id"], {}).get("rows", 0),
        } for s in sources],
    }
    _write_json(reports_dir / "access_ledger.json", ledger)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
