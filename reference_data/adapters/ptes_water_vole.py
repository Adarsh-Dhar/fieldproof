"""PTES National Water Vole Monitoring Programme adapter.

Water vole monitoring uses standardised waterway transects and PTES asks for
negative results as well as positive ones. A documented negative survey is
preserved as a ``survey_metric`` row describing *that* survey's effort,
place and date — it is never turned into a claim of absence.
"""
from __future__ import annotations

from . import common


def normalize_water_vole_monitoring_row(src, raw, source_file, source_row, geometry, data_dir):
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="field_sign_count_per_transect",
        basis_of_record=common.pick(raw, "basis") or "water_vole_monitoring",
    )
    effort_parts = []
    for label, keys in (("transect_m", ("TRANSECT_LENGTH_M", "transect_length_m", "SURVEY_LENGTH_M", "length_m")),
                        ("site", ("SITE_ID", "site_id", "MONITORING_SITE", "site_code")),
                        ("transect", ("TRANSECT_ID", "transect_id", "TRANSECT_CODE")),
                        ("season", ("SEASON", "season", "SURVEY_SEASON"))):
        for k in keys:
            v = raw.get(k)
            if v not in (None, ""):
                effort_parts.append(f"{label}={v}")
                break
    if effort_parts:
        composed = "; ".join(effort_parts)
        existing = rec.get("sampling_effort") or ""
        rec["sampling_effort"] = composed if not existing or existing in effort_parts else f"{composed}; {existing}"
    # Explicit presence/absence language from the surveyor is preserved in
    # occurrence_status; zero field signs stay zero — they are evidence about
    # the surveyed transect only.
    return rec


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    return normalize_water_vole_monitoring_row(
        src, raw, source_file, source_row, geometry, data_dir)
