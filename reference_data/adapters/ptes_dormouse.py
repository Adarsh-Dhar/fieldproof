"""PTES dormouse adapters — National Dormouse Monitoring Programme (NDMP)
and National Dormouse Database (NDD) are deliberately separate.

NDMP rows are structured monitoring metrics (counts per box check with
effort); NDD rows are individual/anecdotal occurrences. They share a
provider but not a record meaning, so they are never merged.
"""
from __future__ import annotations

from . import common


def normalize_ndmp_monitoring_row(src, raw, source_file, source_row, geometry, data_dir):
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="dormouse_count_per_check",
        basis_of_record=common.pick(raw, "basis") or "ndmp_monitoring",
    )
    # Sampling effort: boxes checked / visits / season where supplied.
    effort_parts = []
    for label, keys in (("boxes", ("N_BOXES", "boxes", "n_boxes", "BOXES_CHECKED")),
                        ("visits", ("N_VISITS", "visits", "VISITS")),
                        ("season", ("SEASON", "season", "VISIT_SEASON"))):
        for k in keys:
            v = raw.get(k)
            if v not in (None, ""):
                effort_parts.append(f"{label}={v}")
                break
    if effort_parts:
        composed = "; ".join(effort_parts)
        existing = rec.get("sampling_effort") or ""
        rec["sampling_effort"] = composed if not existing or existing in effort_parts else f"{composed}; {existing}"
    return rec


def normalize_ndd_occurrence_row(src, raw, source_file, source_row, geometry, data_dir):
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="occurrence",
        geometry=geometry, data_dir=data_dir,
        quantity_type="occurrence",
        basis_of_record=common.pick(raw, "basis") or "ndd_record",
    )
    # NDD evidence types (sighting, nest, chewed nut, tunnel) are kept in
    # basis_of_record/raw_properties; they are not interchangeable evidence.
    return rec


_HANDLERS = {
    "ptes_dormouse_ndmp": normalize_ndmp_monitoring_row,
    "ptes_dormouse_ndd": normalize_ndd_occurrence_row,
    "ptes_dormouse_monitoring": normalize_ndmp_monitoring_row,
}


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    handler = _HANDLERS.get(src.get("id"), normalize_ndd_occurrence_row)
    return handler(src, raw, source_file, source_row, geometry, data_dir)
