"""British Trust for Ornithology (BTO) source adapters.

Three distinct record meanings are kept separate:

* Bird Atlas rows are ``distribution_summary`` — a detection flag on a grid
  square, never an individual bird count.
* WeBS annual rows are ``survey_metric`` with ``annual_peak_count`` /
  ``site_total_count`` semantics.
* Detailed WeBS rows are ``survey_metric`` per count period.
"""
from __future__ import annotations

import csv
from pathlib import Path

from . import common

_SPECIES_MAP_CACHE = {}

# BTO bird-atlas species codes -> scientific names, from the lookup file the
# Zenodo record ships alongside the detection data.
_SPECIES_LOOKUP_NAMES = (
    "species_lookup", "species_codes", "bto_species", "species",
    "atlas_species", "lookup",
)


def _bto_species_map(data_dir):
    """Find a BTO code->name lookup CSV inside the raw atlas directory."""
    if data_dir is None:
        return {}
    key = str(data_dir)
    if key in _SPECIES_MAP_CACHE:
        return _SPECIES_MAP_CACHE[key]
    out = {}
    root = Path(data_dir) / "raw" / "bto_bird_atlas_2007_11"
    if root.is_dir():
        for path in sorted(root.rglob("*.csv")):
            low = path.name.lower()
            if not any(t in low for t in _SPECIES_LOOKUP_NAMES):
                continue
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        code = (row.get("SPECIES_CODE") or row.get("BTO_CODE")
                                or row.get("code") or row.get("species_code")
                                or "").strip()
                        name = (row.get("SCIENTIFIC_NAME") or row.get("scientific")
                                or row.get("latin_name") or row.get("name")
                                or "").strip()
                        if code and name:
                            out[code] = name
            except Exception:
                continue
            if out:
                break
    _SPECIES_MAP_CACHE[key] = out
    return out


def _atlas_species(raw, data_dir):
    sci = common.pick(raw, "scientific_name")
    if sci:
        return sci
    code = (raw.get("SPECIES_CODE") or raw.get("BTO_CODE")
            or raw.get("species_code") or raw.get("code") or "").strip()
    if code:
        return _bto_species_map(data_dir).get(code, "")
    return ""


def _bird_atlas(src, raw, source_file, source_row, geometry, data_dir):
    """Atlas detection rows: presence/absence per grid square per period."""
    sci = _atlas_species(raw, data_dir)
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="distribution_summary",
        geometry=geometry, data_dir=data_dir,
        quantity_type="detection_or_distribution",
        basis_of_record=common.pick(raw, "basis") or "atlas_survey",
    )
    if sci and not rec.get("scientific_name"):
        rec["scientific_name"] = sci
    # A detection flag is not a count: only carry quantity when the source
    # actually supplies an abundance/detection metric.
    q = common.maybe_float(common.pick(raw, "quantity"))
    if q == "":
        rec["quantity"] = ""
    # Atlas cells are generalised squares; keep the source grid extent.
    grid = common.pick(raw, "grid_reference")
    if grid and not rec.get("grid_reference"):
        rec["grid_reference"] = grid
    return rec


def _webs_annual(src, raw, source_file, source_row, geometry, data_dir):
    """Public annual peak/site totals — aggregate survey metrics."""
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="annual_peak_count",
        basis_of_record=common.pick(raw, "basis") or "wetland_bird_survey",
    )
    # WeBS annual files key the season as e.g. '2024/25'; keep it as the
    # event date when no explicit date exists.
    if not rec.get("event_date"):
        season = (raw.get("SEASON") or raw.get("season")
                  or raw.get("COUNT_SEASON") or raw.get("year") or "")
        if season:
            rec["event_date"] = str(season)
    return rec


def _webs_detailed(src, raw, source_file, source_row, geometry, data_dir):
    """Detailed monthly site/sector counts from an authorised export."""
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="site_count",
        basis_of_record=common.pick(raw, "basis") or "wetland_bird_survey",
    )
    if not rec.get("event_date"):
        month = (raw.get("COUNT_MONTH") or raw.get("MONTH")
                 or raw.get("COUNT_DATE") or "")
        if month:
            rec["event_date"] = str(month)
    return rec


_HANDLERS = {
    "bto_bird_atlas_2007_11": _bird_atlas,
    "bto_webs_public_annual_summary": _webs_annual,
    "bto_webs_detailed_site_data": _webs_detailed,
    "bto_wetland_bird_survey": _webs_detailed,
}


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    handler = _HANDLERS.get(src.get("id"), _webs_detailed)
    return handler(src, raw, source_file, source_row, geometry, data_dir)
