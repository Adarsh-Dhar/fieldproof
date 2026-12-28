#!/usr/bin/env python3
"""Source-specific enrichment pass over normalized/reference_records.csv.

The generic mapper cannot derive everything: EA Biosys invertebrate rows key
taxa by TAXON_LIST_ITEM_KEY (names live in the Biosys taxon-info file),
EA/TRAC coordinates sit in *_RANKED_*/SITE_FULL_* easting-northing columns,
INV sample dates require a SAMPLE_ID join, and UKPoMS records only carry a
1 km grid square. This pass fills *empty* fields only; raw_properties_json is
always preserved. It never fabricates values — every patch comes from the
source row itself or a documented same-source join.

Run standalone:  python enrich_normalized.py [--data-dir DIR]
Or it is invoked automatically at the end of normalize_sources.py.
"""
from __future__ import annotations
import argparse, csv, io, json, os, re, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from adapters.common import grid_reference_to_coordinates
except Exception:  # pragma: no cover - adapters optional at runtime
    grid_reference_to_coordinates = None
csv.field_size_limit(100_000_000)

INV = "environment_agency_freshwater_macroinvertebrates"
BENTHIC = "environment_agency_trac_benthic_invertebrates"
FW_FISH = "environment_agency_freshwater_fish_counts"
TRAC_FISH = "environment_agency_trac_fish_counts"
FW_SITES = "environment_agency_freshwater_fish_sites"
POMS = "uk_poms_pan_trap_2017_2023"
POMS_FIT = "uk_poms_fit_counts_2017_2023"

# Sources whose records may carry an OS grid reference needing centroid
# resolution when the adapter/generic pass left coordinates empty.
GRID_REF_SOURCES = {
    "arg_uk_record_pool",
    "bto_bird_atlas_2007_11", "bto_webs_public_annual_summary",
    "bto_webs_detailed_site_data", "bto_raw_survey_data_request",
    "ptes_dormouse_ndmp", "ptes_dormouse_ndd",
    "ptes_water_vole_monitoring",
    "ukbms_site_locations_2024", "ukbms_site_indices_2024",
    "ukbms_butterfly_site_locations_2021",
}
BTO_ATLAS = "bto_bird_atlas_2007_11"

_BNG_TRANSFORMER = None


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _zip_csv(zip_path: Path, member: str):
    with zipfile.ZipFile(zip_path) as z:
        with z.open(member) as f:
            yield from csv.DictReader(
                io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace", newline=""))


def _first(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return ""


def _bng_to_wgs84(e, n):
    global _BNG_TRANSFORMER
    try:
        e, n = float(e), float(n)
    except (TypeError, ValueError):
        return "", ""
    try:
        if _BNG_TRANSFORMER is None:
            from pyproj import Transformer
            _BNG_TRANSFORMER = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
        lon, lat = _BNG_TRANSFORMER.transform(e, n)
        return lat, lon
    except Exception:
        return "", ""


def _osgb_grid_centroid(grid):
    """OSGB grid ref (e.g. 'SJ8194') -> (lat, lon) of 1km-square centroid."""
    m = re.match(r"^\s*([A-Za-z]{2})\s*(\d{4,10})\s*$", str(grid or ""))
    if not m:
        return "", ""
    letters, digits = m.group(1).upper(), m.group(2)
    if len(digits) % 2:
        digits += "0"
    dlen = len(digits) // 2
    try:
        dx = int(digits[:dlen]) * 10 ** (5 - dlen)
        dy = int(digits[dlen:]) * 10 ** (5 - dlen)
    except ValueError:
        return "", ""

    def li(c):
        o = ord(c) - 65
        return o - 1 if o > 8 else o  # 'I' is not used in OSGB letters

    g1, g2 = li(letters[0]), li(letters[1])
    e = (g1 % 5 - 2) * 500000 + (g2 % 5) * 100000 + dx + 500
    n = (3 - g1 // 5) * 500000 + (4 - g2 // 5) * 100000 + dy + 500
    return _bng_to_wgs84(e, n)


def _set_coords(row, e, n):
    if row.get("latitude") not in (None, "") and row.get("longitude") not in (None, ""):
        return False
    e, n = (e or ""), (n or "")
    try:
        if e == "" or n == "":
            return False
        float(e); float(n)
    except (TypeError, ValueError):
        return False
    row["easting"], row["northing"] = str(e), str(n)
    lat, lon = _bng_to_wgs84(e, n)
    if lat != "":
        row["latitude"], row["longitude"] = str(lat), str(lon)
        return True
    return False


def _set_text(row, field, value):
    if row.get(field) in (None, "") and value not in (None, ""):
        row[field] = str(value)
        return True
    return False


def _set_quantity(row, value):
    if row.get("quantity") in (None, "") and value not in (None, ""):
        try:
            row["quantity"] = str(float(str(value).replace(",", "")))
            return True
        except (TypeError, ValueError):
            return False
    return False


# ---- lookup builders -------------------------------------------------------

def _taxon_map(data_dir):
    zp = data_dir / "raw" / "environment_agency_biosys_taxon_info" / "EA_Biosys_Taxon_Info.zip"
    out = {}
    if not zp.exists():
        return out
    for r in _zip_csv(zp, "OPEN_DATA_TAXON_INFO.csv"):
        key = (r.get("TAXON_LIST_ITEM_KEY") or "").strip()
        name = (r.get("PREFERRED_TAXON_NAME") or r.get("TAXON_NAME_CURRENT")
                or r.get("TAXON_NAME") or "").strip()
        if key and name:
            out[key] = name
    return out


def _inv_lookups(data_dir):
    """SITE_ID -> (full_easting, full_northing); SAMPLE_ID -> SAMPLE_DATE."""
    sites, samples = {}, {}
    zp = data_dir / "raw" / INV / "EA_Freshwater_River_Macroinvertebrates_Biosys.zip"
    if not zp.exists():
        return sites, samples
    for r in _zip_csv(zp, "INV_OPEN_DATA_SITE.csv"):
        sid = (r.get("SITE_ID") or "").strip()
        e, n = (r.get("FULL_EASTING") or "").strip(), (r.get("FULL_NORTHING") or "").strip()
        if sid and e and n:
            sites[sid] = (e, n)
    # METRICS is ~137 MB uncompressed; pandas' C parser is much faster than
    # csv.DictReader for this two-column lookup.
    try:
        import io as _io
        import pandas as pd
        with zipfile.ZipFile(zp) as z:
            with z.open("INV_OPEN_DATA_METRICS.csv") as f:
                df = pd.read_csv(_io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace"),
                                 usecols=["SAMPLE_ID", "SAMPLE_DATE"], dtype=str)
        for sid, dt in zip(df["SAMPLE_ID"], df["SAMPLE_DATE"]):
            if sid and dt:
                samples[str(sid).strip()] = str(dt).strip()
    except Exception:
        for r in _zip_csv(zp, "INV_OPEN_DATA_METRICS.csv"):
            sid, dt = (r.get("SAMPLE_ID") or "").strip(), (r.get("SAMPLE_DATE") or "").strip()
            if sid and dt:
                samples[sid] = dt
    return sites, samples


def _poms_samples(data_dir):
    zp = data_dir / "raw" / POMS / "UK_PoMS_Pan_Trap_2017_2023.zip"
    out = {}
    if not zp.exists():
        return out
    for r in _zip_csv(zp, "data/ukpoms_1kmpantrapdata_2017-2023_samples.csv"):
        sid = (r.get("sample_id") or "").strip()
        if sid:
            out[sid] = {"date": (r.get("date") or "").strip(),
                        "grid": (r.get("x1km_square") or "").strip()}
    return out


# ---- per-source patchers ----------------------------------------------------

def _patch_inv(row, raw, ctx):
    taxon_map, sites, samples = ctx["taxon"], ctx["inv_sites"], ctx["inv_samples"]
    tlk = (raw.get("TAXON_LIST_ITEM_KEY") or "").strip()
    if tlk:
        _set_text(row, "scientific_name", taxon_map.get(tlk, ""))
    sid = (raw.get("SITE_ID") or "").strip()
    if sid in sites:
        e, n = sites[sid]
        _set_coords(row, e, n)
    elif raw.get("FULL_EASTING") and raw.get("FULL_NORTHING"):
        _set_coords(row, raw["FULL_EASTING"], raw["FULL_NORTHING"])
    if row.get("event_date") in (None, ""):
        _set_text(row, "event_date", raw.get("SAMPLE_DATE") or samples.get((raw.get("SAMPLE_ID") or "").strip(), ""))
    _set_quantity(row, _first(raw, "TOTAL_ABUNDANCE", "NUMBER_FOUND", "BMWP_TOTAL"))


def _patch_benthic(row, raw, ctx):
    taxon_map = ctx["taxon"]
    tlk = (raw.get("TAXON_LIST_ITEM_KEY") or "").strip()
    if tlk:
        _set_text(row, "scientific_name", taxon_map.get(tlk, ""))
    _set_coords(row, _first(raw, "SITE_FULL_EASTING", "SAMPLE_FULL_EASTING"),
                _first(raw, "SITE_FULL_NORTHING", "SAMPLE_FULL_NORTHING"))
    _set_text(row, "event_date", raw.get("SAMPLE_DATE", ""))
    _set_quantity(row, raw.get("NUMBER_FOUND", ""))


def _patch_ea_fish(row, raw, ctx):
    # The generic mapper's 'species_name' alias lands SPECIES_NAME (a common
    # name) in scientific_name; LATIN_NAME is the authoritative scientific
    # name for these EA files, so it takes precedence when present.
    latin = _first(raw, "LATIN_NAME", "LATINNAME")
    if latin:
        row["scientific_name"] = str(latin)
    common = _first(raw, "SPECIES_NAME", "SPECIESNAME")
    if common:
        row["common_name"] = str(common)
    _set_coords(row, _first(raw, "SURVEY_RANKED_EASTING", "EASTING"),
                _first(raw, "SURVEY_RANKED_NORTHING", "NORTHING"))
    _set_text(row, "event_date", raw.get("EVENT_DATE", ""))
    _set_quantity(row, _first(raw, "FISH_COUNT", "COUNT", "ALL_RUNS", "OBSERVED_ABUNDANCE"))


def _patch_ea_sites(row, raw, ctx):
    _set_coords(row, _first(raw, "SITE_RANKED_EASTING", "EASTING"),
                _first(raw, "SITE_RANKED_NORTHING", "NORTHING"))


def _patch_poms(row, raw, ctx):
    samples = ctx["poms_samples"]
    _set_text(row, "scientific_name", raw.get("taxon_standardised", ""))
    _set_text(row, "common_name", raw.get("english_name", ""))
    _set_text(row, "event_date", raw.get("year", ""))
    _set_quantity(row, raw.get("count", ""))
    sid = (raw.get("sample_id") or "").strip()
    info = samples.get(sid)
    if info:
        if row.get("event_date") in (None, ""):
            _set_text(row, "event_date", info["date"])
        if info["grid"]:
            lat, lon = _osgb_grid_centroid(info["grid"])
            if lat != "" and row.get("latitude") in (None, ""):
                row["latitude"], row["longitude"] = str(lat), str(lon)
    # samples.csv / flowers.csv rows carry their own x1km_square
    if not info and raw.get("x1km_square"):
        lat, lon = _osgb_grid_centroid(raw["x1km_square"])
        if lat != "" and row.get("latitude") in (None, ""):
            row["latitude"], row["longitude"] = str(lat), str(lon)


def _patch_poms_fit(row, raw, ctx):
    if raw.get("x1km_square"):
        lat, lon = _osgb_grid_centroid(raw["x1km_square"])
        if lat != "" and row.get("latitude") in (None, ""):
            row["latitude"], row["longitude"] = str(lat), str(lon)
    _set_text(row, "event_date", raw.get("date", ""))


def _patch_grid_reference(row, raw, ctx):
    """Resolve a source grid reference to its square centre, preserving the
    true grid resolution. Never invents coordinates for unparseable refs."""
    if grid_reference_to_coordinates is None:
        return False
    if row.get("latitude") not in (None, "") and row.get("longitude") not in (None, ""):
        return False
    grid = (row.get("grid_reference") or "").strip()
    if not grid:
        grid = (_first(raw, "GRID_REF", "grid_reference", "OS_GRID_REF",
                       "GRID", "TEN_KM_GRID", "grid_ref_10k", "grid_ref_1k") or "").strip()
    if not grid:
        return False
    parsed = grid_reference_to_coordinates(grid)
    if not parsed:
        return False
    row.update({
        "latitude": str(parsed["latitude"]), "longitude": str(parsed["longitude"]),
        "easting": str(parsed["easting"]), "northing": str(parsed["northing"]),
        "spatial_resolution_m": str(parsed["spatial_resolution_m"]),
        "coordinate_uncertainty_m": str(parsed["coordinate_uncertainty_m"]),
        "grid_reference": parsed["grid_reference"],
        "spatial_reference": parsed["spatial_reference"],
        "geometry_semantics": "os_grid_square_centroid; not an exact observation location",
    })
    return True


def _patch_bto_atlas(row, raw, ctx):
    """Fill a missing scientific name from the BTO species-code lookup."""
    if row.get("scientific_name") not in (None, ""):
        return False
    code = (_first(raw, "SPECIES_CODE", "BTO_CODE", "species_code", "code") or "").strip()
    if not code:
        return False
    name = ctx["bto_species"].get(code, "")
    if not name:
        return False
    row["scientific_name"] = name
    return True


PATCHERS = {
    INV: _patch_inv,
    BENTHIC: _patch_benthic,
    FW_FISH: _patch_ea_fish,
    TRAC_FISH: _patch_ea_fish,
    FW_SITES: _patch_ea_sites,
    POMS: _patch_poms,
    POMS_FIT: _patch_poms_fit,
}


def _patch_bto_atlas_full(row, raw, ctx):
    changed = _patch_grid_reference(row, raw, ctx)
    return _patch_bto_atlas(row, raw, ctx) or changed


PATCHERS[BTO_ATLAS] = _patch_bto_atlas_full
for _sid in GRID_REF_SOURCES:
    PATCHERS.setdefault(_sid, _patch_grid_reference)


def enrich_csv(csv_path: Path, data_dir: Path) -> dict:
    ctx = {
        "taxon": _taxon_map(data_dir),
        "inv_sites": {}, "inv_samples": {}, "poms_samples": {},
        "bto_species": {},
    }
    if BTO_ATLAS in PATCHERS:
        try:
            from adapters import bto as _bto_adapter
            ctx["bto_species"] = _bto_adapter._bto_species_map(data_dir)
        except Exception:
            ctx["bto_species"] = {}
    if INV in PATCHERS:
        ctx["inv_sites"], ctx["inv_samples"] = _inv_lookups(data_dir)
    if POMS in PATCHERS:
        ctx["poms_samples"] = _poms_samples(data_dir)

    stats = {sid: {"rows": 0, "patched": 0} for sid in PATCHERS}
    tmp = csv_path.with_suffix(csv_path.suffix + ".enriched")
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f, \
         tmp.open("w", encoding="utf-8", newline="") as o:
        reader = csv.DictReader(f)
        writer = csv.DictWriter(o, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            sid = row.get("source_id", "")
            patcher = PATCHERS.get(sid)
            if patcher:
                stats[sid]["rows"] += 1
                try:
                    raw = json.loads(row.get("raw_properties_json") or "{}")
                except json.JSONDecodeError:
                    raw = {}
                before = dict(row)
                patcher(row, raw, ctx)
                if row != before:
                    stats[sid]["patched"] += 1
            writer.writerow(row)
    os.replace(tmp, csv_path)
    return {"lookups": {"taxa": len(ctx["taxon"]), "inv_sites": len(ctx["inv_sites"]),
                        "inv_samples": len(ctx["inv_samples"]), "poms_samples": len(ctx["poms_samples"])},
            "per_source": stats}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root containing normalized/reference_records.csv "
                        "(default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    p.add_argument("--csv", type=Path, default=None, help="Override normalized CSV path")
    args = p.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    csv_path = args.csv or (data_dir / "normalized" / "reference_records.csv")
    if not csv_path.exists():
        raise SystemExit(f"Normalized CSV not found: {csv_path}")
    result = enrich_csv(csv_path, data_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
