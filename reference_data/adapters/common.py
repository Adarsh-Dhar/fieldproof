"""Shared helpers for source adapters and the generic normaliser.

Single source of truth for the common-field mapping so adapters and
``normalize_sources.py`` produce identical record shapes. Everything here is
deliberately conservative: unknown values stay blank rather than being
invented, and spatial precision is always carried explicitly.
"""
from __future__ import annotations

import csv
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

FIELDS = [
    "record_id", "source_id", "source_record_id", "source_provider", "dataset_title", "record_kind",
    "taxon_group", "scientific_name", "common_name", "taxon_rank", "event_date", "event_date_start",
    "event_date_end", "occurrence_status", "basis_of_record", "verification_status", "quantity", "quantity_type",
    "activity_index", "sampling_effort", "latitude", "longitude", "easting", "northing",
    "coordinate_uncertainty_m", "spatial_resolution_m", "grid_reference", "spatial_reference",
    "geometry_semantics", "geometry_json", "record_confidentiality", "access_permission_ref",
    "commercial_use_allowed", "dataset_commercial_use_allowed", "commercial_use_provenance",
    "licence", "licence_url", "attribution", "dataset_url", "record_url",
    "source_file", "source_row", "raw_properties_json", "retrieved_at", "data_limitations",
    "not_project_survey_evidence", "is_preview_record",
]

ALIASES = {
    "id": ["record_id", "occurrenceid", "occurrence_id", "sample_id", "site_id", "survey_id", "id", "uuid", "recordid", "record_code", "site_code", "site_number", "sitenumber"],
    "scientific_name": ["scientificname", "scientific_name", "taxon_name", "taxonname", "species", "species_name", "taxon", "latin_name", "latinname", "scientific"],
    "common_name": ["vernacularname", "common_name", "commonname", "species_common_name", "english_name", "common"],
    "date": ["eventdate", "event_date", "survey_date", "sample_date", "date", "startdate", "start_date", "visit_date", "count_date", "season", "year", "survey_year", "count_year", "recorddate", "record_date"],
    "date_start": ["eventdatestart", "event_date_start", "start_date", "valid_start", "period_start"],
    "date_end": ["eventdateend", "event_date_end", "end_date", "valid_end", "period_end"],
    "lat": ["decimallatitude", "decimal_latitude", "latitude", "lat", "y_latitude", "centroid_lat"],
    "lon": ["decimallongitude", "decimal_longitude", "longitude", "lon", "long", "x_longitude", "centroid_lon"],
    "easting": ["easting", "eastings", "x", "x_coordinate", "site_easting", "grid_easting", "full_easting", "easting_m"],
    "northing": ["northing", "northings", "y", "y_coordinate", "site_northing", "grid_northing", "full_northing", "northing_m"],
    "quantity": ["organismquantity", "quantity", "count", "individuals", "number", "abundance", "total_count", "peak_count", "site_total", "n_dormice", "dormice_count", "field_signs", "signs", "detections", "index_value", "relative_abundance_index", "site_index"],
    "quantity_type": ["quantity_type", "quantitytype", "measure", "metric_name", "count_type", "value_type"],
    "basis": ["basisofrecord", "basis_of_record", "record_type", "survey_method", "method", "survey_type", "observation_type"],
    "status": ["occurrencestatus", "occurrence_status", "presence", "result", "species_status", "survey_result", "outcome"],
    "verification": ["verificationstatus", "verification_status", "verified", "record_status", "quality_status", "determinationverified", "vc_status", "verification", "identificationverificationstatus", "verificationstate", "verification_state"],
    "uncertainty": ["coordinateuncertaintyinmeters", "coordinate_uncertainty_m", "coordinate_uncertainty", "accuracy_m", "uncertainty_m"],
    "grid_reference": ["gridref", "grid_reference", "os_grid_ref", "osgb_grid_ref", "grid_square", "x1km_square", "site_grid_ref", "grid", "ten_km_grid", "grid_ref_10k", "grid_ref_1k"],
    "spatial_resolution": ["spatialresolutionm", "spatial_resolution_m", "resolution_m", "grid_resolution_m", "coordinate_precision_m"],
    "sampling_effort": ["sampling_effort", "survey_effort", "effort", "n_boxes", "boxes_checked", "n_visits", "visits", "transect_length_m", "survey_length_m", "transect_length", "effort_description"],
    "confidentiality": ["confidentiality", "sensitivity", "sensitive", "data_sensitivity", "sensitive_species_flag"],
    "permission_ref": ["access_permission_ref", "permissionref", "licence_reference", "data_request_ref", "permission_reference", "data_owner"],
    "commercial_use_allowed": ["commercial_use_allowed", "commercialuseallowed", "commercial_use", "commercial_permission", "commercialpermission", "commercial_license", "commerciallicence", "commercial_rights", "commercialrights"],
}

# Verification values are preserved verbatim (lower-cased) — a source that says
# "unconfirmed" must not be silently promoted to verified.
VERIFICATION_NOT_SUPPLIED = "not_supplied_by_adapter"


def norm_key(k):
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def pick(row, key):
    by = {norm_key(k): v for k, v in row.items()}
    for alias in ALIASES.get(key, []):
        if norm_key(alias) in by and by[norm_key(alias)] not in (None, ""):
            return by[norm_key(alias)]
    return ""


def maybe_float(v):
    try:
        if v in (None, ""):
            return ""
        value = float(str(v).replace(",", ""))
        if not math.isfinite(value):
            return ""
        return value
    except Exception:
        return ""


def transform_xy(easting, northing, crs):
    if easting == "" or northing == "":
        return "", ""
    if crs in ("EPSG:27700", "27700", "OSGB 1936 / British National Grid"):
        try:
            from pyproj import Transformer
            tr = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
            lon, lat = tr.transform(float(easting), float(northing))
            return lat, lon
        except Exception:
            return "", ""
    return "", ""


_BNG_TRANSFORMER = None


def bng_to_wgs84(e, n):
    """EPSG:27700 easting/northing -> (lat, lon); ("", "") when unavailable."""
    global _BNG_TRANSFORMER
    try:
        e, n = float(e), float(n)
    except (TypeError, ValueError):
        return "", ""
    try:
        if _BNG_TRANSFORMER is None:
            from pyproj import Transformer
            _BNG_TRANSFORMER = Transformer.from_crs(
                "EPSG:27700", "EPSG:4326", always_xy=True)
        lon, lat = _BNG_TRANSFORMER.transform(e, n)
        return lat, lon
    except Exception:
        return "", ""


def grid_reference_to_coordinates(grid_ref):
    """Parse an OS grid reference into centre coordinates + true precision.

    Returns a dict with latitude, longitude, easting, northing,
    spatial_resolution_m, coordinate_uncertainty_m and grid_reference, or
    None when the reference cannot be parsed. The square centre is reported
    with the *actual* grid resolution — a 10 km square centre is never
    presented as an exact animal location.
    """
    text = str(grid_ref or "").strip().upper().replace(" ", "")
    m = re.match(r"^([A-Z]{2})(\d{0,10})$", text)
    if not m:
        return None
    letters, digits = m.group(1), m.group(2)
    if len(digits) % 2:
        digits += "0"
    pairs = len(digits) // 2
    if pairs > 5:
        return None
    try:
        dx = int(digits[:pairs]) if pairs else 0
        dy = int(digits[pairs:]) if pairs else 0
    except ValueError:
        return None
    resolution_m = 100000.0 / (10 ** pairs)  # 100km,10km,1km,100m,10m,1m
    # Within-square offset: the digits address the SW corner at `resolution`
    # granularity only when the digit count matches; extra precision in the
    # digits is already captured by `pairs`. Add half a square for the centre.
    cell = resolution_m
    try:
        if pairs:
            # digits are the coordinates *within* the 100km square at 10m-ish
            # precision derived from pair count; scale to metres.
            scale = 10 ** (5 - pairs) if pairs <= 5 else 1
            dx_m = dx * scale
            dy_m = dy * scale
        else:
            dx_m = dy_m = 0.0
    except Exception:
        return None

    def li(c):
        o = ord(c) - 65
        return o - 1 if o > 8 else o  # 'I' is not used in OS grid letters

    g1, g2 = li(letters[0]), li(letters[1])
    e = (g1 % 5 - 2) * 500000 + (g2 % 5) * 100000 + dx_m + cell / 2
    n = (3 - g1 // 5) * 500000 + (4 - g2 // 5) * 100000 + dy_m + cell / 2
    lat, lon = bng_to_wgs84(e, n)
    if lat == "":
        return None
    return {
        "latitude": lat, "longitude": lon,
        "easting": e, "northing": n,
        "spatial_resolution_m": cell,
        "coordinate_uncertainty_m": round(cell * math.sqrt(0.5), 1),
        "grid_reference": str(grid_ref).strip(),
        "spatial_reference": "EPSG:27700",
    }


def _bool_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    low = str(value).strip().lower()
    if low in ("true", "1", "yes"):
        return "true"
    if low in ("false", "0", "no", ""):
        return "false"
    return str(value)


def source_meta(src):
    dataset_commercial = src.get("commercial_use_allowed")
    return {
        "source_id": src["id"], "source_provider": src["provider"], "dataset_title": src["title"],
        "licence": src.get("license", ""), "licence_url": src.get("license_url", ""), "attribution": src.get("attribution", ""),
        "dataset_url": src.get("landing_url", ""), "retrieved_at": datetime.now(timezone.utc).date().isoformat(),
        "data_limitations": "; ".join(src.get("caveats", [])), "not_project_survey_evidence": True,
        # Dataset-level permission stays dataset-scoped. commercial_use_allowed
        # is reserved for record-level/provider-issued permission only.
        "dataset_commercial_use_allowed": _bool_text(dataset_commercial),
        "commercial_use_allowed": "",
        "commercial_use_provenance": "",
        "access_permission_ref": src.get("access_permission_ref", ""),
    }


def _verification(raw):
    value = pick(raw, "verification")
    if value in (None, ""):
        return VERIFICATION_NOT_SUPPLIED
    return str(value).strip().lower()


def make_row(src, raw, source_file, source_row, record_kind=None, geometry=None,
             data_dir=None, **overrides):
    """Build a common-schema record from a raw source row.

    ``overrides`` lets adapters set record_kind, quantity_type,
    occurrence_status, coordinate fields, grid fields etc. after the generic
    mapping. Original source fields are always kept in raw_properties_json.
    """
    meta = source_meta(src)
    sci = pick(raw, "scientific_name")
    common = pick(raw, "common_name")
    eid = pick(raw, "id") or f"{Path(str(source_file)).name}:{source_row}"
    date = pick(raw, "date")
    e = maybe_float(pick(raw, "easting")); n = maybe_float(pick(raw, "northing"))
    lat = maybe_float(pick(raw, "lat")); lon = maybe_float(pick(raw, "lon"))
    if (lat == "" or lon == "") and e != "" and n != "":
        lat, lon = transform_xy(e, n, src.get("source_crs", ""))
    quantity = maybe_float(pick(raw, "quantity"))
    out = {k: "" for k in FIELDS}
    out.update(meta)
    safe_sf = re.sub(r"[^A-Za-z0-9_.!:-]", "_", str(source_file))
    out.update({
        "record_id": f"{src['id']}:{eid}:{safe_sf}:{source_row}", "source_record_id": eid,
        "record_kind": record_kind or ("occurrence" if sci else "unknown"),
        "taxon_group": ";".join(src.get("organism_groups", [])), "scientific_name": sci, "common_name": common,
        "event_date": date,
        "event_date_start": pick(raw, "date_start"), "event_date_end": pick(raw, "date_end"),
        "occurrence_status": pick(raw, "status"), "basis_of_record": pick(raw, "basis"),
        "verification_status": _verification(raw), "quantity": quantity,
        "quantity_type": pick(raw, "quantity_type"),
        "sampling_effort": pick(raw, "sampling_effort"),
        "latitude": lat, "longitude": lon,
        "easting": e, "northing": n, "coordinate_uncertainty_m": maybe_float(pick(raw, "uncertainty")),
        "spatial_resolution_m": maybe_float(pick(raw, "spatial_resolution")),
        "grid_reference": pick(raw, "grid_reference"),
        "spatial_reference": src.get("source_crs", ""),
        "geometry_semantics": "source_geometry_or_source_coordinates; inspect dataset metadata",
        "geometry_json": json.dumps(geometry, ensure_ascii=False, separators=(",", ":")) if geometry is not None else "",
        "record_confidentiality": pick(raw, "confidentiality"),
        "source_file": str(source_file), "source_row": source_row,
        "raw_properties_json": json.dumps(raw, ensure_ascii=False, separators=(",", ":"), default=str),
        "is_preview_record": False,
    })
    record_commercial = pick(raw, "commercial_use_allowed")
    if record_commercial not in (None, ""):
        out["commercial_use_allowed"] = _bool_text(record_commercial)
        out["commercial_use_provenance"] = "source_record"
    out.update({k: v for k, v in overrides.items() if k in out})
    if "commercial_use_allowed" in overrides:
        out["commercial_use_provenance"] = \
            overrides.get("commercial_use_provenance") or "adapter"
    return out


def read_delimited_rows(path, delimiter=None):
    """Read a delimited text file (UTF-8 BOM tolerant)."""
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        sample = f.read(8192); f.seek(0)
        if delimiter:
            reader = csv.DictReader(f, delimiter=delimiter)
        else:
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except Exception:
                dialect = csv.excel
            reader = csv.DictReader(f, dialect=dialect)
        yield from reader
