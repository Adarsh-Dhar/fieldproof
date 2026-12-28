"""ARG UK Record Pool adapter.

Record Pool CSV exports carry OS grid references rather than coordinates for
many records. Grid squares are resolved to their *centre* with the true
resolution preserved in ``spatial_resolution_m`` /
``coordinate_uncertainty_m`` — a 10 km square is never shown as an exact
animal location. Verification status supplied by the pool is preserved.
"""
from __future__ import annotations

from . import common


def _apply_grid(rec, raw):
    """Fill coordinates from a source grid reference when lat/lon are absent."""
    if rec.get("latitude") not in (None, "") and rec.get("longitude") not in (None, ""):
        return rec
    grid = common.pick(raw, "grid_reference") or rec.get("grid_reference") or ""
    if not grid:
        return rec
    parsed = common.grid_reference_to_coordinates(grid)
    if not parsed:
        return rec
    rec.update({
        "latitude": parsed["latitude"], "longitude": parsed["longitude"],
        "easting": parsed["easting"], "northing": parsed["northing"],
        "spatial_resolution_m": parsed["spatial_resolution_m"],
        "coordinate_uncertainty_m": parsed["coordinate_uncertainty_m"],
        "grid_reference": parsed["grid_reference"],
        "spatial_reference": parsed["spatial_reference"],
        "geometry_semantics": "os_grid_square_centroid; not an exact observation location",
    })
    return rec


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="occurrence",
        geometry=geometry, data_dir=data_dir,
        quantity_type="occurrence",
        basis_of_record=common.pick(raw, "basis") or "record_pool_record",
    )
    rec = _apply_grid(rec, raw)
    # Sensitive-species flag -> confidentiality marker for downstream gating.
    sensitive = (raw.get("SENSITIVE") or raw.get("sensitive")
                 or raw.get("PROTECTED") or raw.get("CONFIDENTIAL") or "")
    if str(sensitive).strip().lower() in ("1", "true", "yes", "y"):
        rec["record_confidentiality"] = "sensitive_species_generalised"
    elif not rec.get("record_confidentiality"):
        conf = common.pick(raw, "confidentiality")
        if conf:
            rec["record_confidentiality"] = str(conf)
    # Preserve the pool's own resolution statement when supplied.
    if not rec.get("spatial_resolution_m"):
        res = common.maybe_float(common.pick(raw, "spatial_resolution"))
        if res != "":
            rec["spatial_resolution_m"] = res
    return rec
