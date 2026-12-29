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
import io
import zipfile
from pathlib import Path

from . import common
from .common import norm_key

_SPECIES_MAP_CACHE = {}

# BTO bird-atlas species codes -> scientific names, from the lookup file the
# Zenodo record ships alongside the detection data (inside the zip).
_SPECIES_LOOKUP_NAMES = (
    "species_lookup", "species_codes", "bto_species", "species",
    "atlas_species", "lookup",
)

# Normalised (lowercase, alphanumeric-only) column names for the code->name
# lookup. Covers both the Zenodo export (``speccode``/``scientific_name``/
# ``english_name``) and uppercase variants.
_LOOKUP_CODE_KEYS = ("speccode", "btocode", "speciescode", "code",
                     "btospeciescode")
_LOOKUP_NAME_KEYS = ("scientificname", "scientific", "latinname", "name",
                     "taxonname")
_LOOKUP_COMMON_KEYS = ("englishname", "commonname", "vernacularname")


def _lookup_row_maps(row):
    """Case/separator-insensitive view of a delimited row."""
    return {norm_key(k): v for k, v in row.items()}


def _first_present(low, keys):
    for k in keys:
        v = low.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _iter_lookup_rows(root):
    """Yield (reader-row-dicts) from lookup CSVs, loose or inside zips."""
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        low_name = path.name.lower()
        if path.suffix.lower() == ".csv" and any(
                t in low_name for t in _SPECIES_LOOKUP_NAMES):
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as f:
                    yield from csv.DictReader(f)
            except Exception:
                continue
        elif path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as z:
                    for member in z.namelist():
                        mname = Path(member).name.lower()
                        if not mname.endswith(".csv") or not any(
                                t in mname for t in _SPECIES_LOOKUP_NAMES):
                            continue
                        try:
                            with z.open(member) as rawf:
                                tf = io.TextIOWrapper(
                                    rawf, encoding="utf-8-sig",
                                    errors="replace", newline="")
                                yield from csv.DictReader(tf)
                        except Exception:
                            continue
            except zipfile.BadZipFile:
                continue


def _bto_species_map(data_dir):
    """Find a BTO code->(scientific, common) lookup in the raw atlas dir."""
    if data_dir is None:
        return {}
    key = str(data_dir)
    if key in _SPECIES_MAP_CACHE:
        return _SPECIES_MAP_CACHE[key]
    out = {}
    root = Path(data_dir) / "raw" / "bto_bird_atlas_2007_11"
    if root.is_dir():
        for row in _iter_lookup_rows(root):
            low = _lookup_row_maps(row)
            code = _first_present(low, _LOOKUP_CODE_KEYS)
            name = _first_present(low, _LOOKUP_NAME_KEYS)
            common_name = _first_present(low, _LOOKUP_COMMON_KEYS)
            if code and name:
                out[code] = (name, common_name)
    _SPECIES_MAP_CACHE[key] = out
    return out


def _atlas_species(raw, data_dir):
    """Resolve (scientific_name, common_name) for an atlas row."""
    sci = common.pick(raw, "scientific_name")
    com = common.pick(raw, "common_name")
    low = _lookup_row_maps(raw)
    code = _first_present(low, _LOOKUP_CODE_KEYS)
    if code:
        hit = _bto_species_map(data_dir).get(code)
        if hit:
            sci = sci or hit[0]
            com = com or hit[1]
    return sci, com


_ATLAS_MEMBER_NAMES = ("distributions.csv",)

_SEASON_BASIS = {"B": "bird_atlas_breeding", "W": "bird_atlas_winter"}


def _is_atlas_distribution_file(source_file):
    """Only the per-grid-square detection table is an atlas record; the
    lookup/benchmark/changes members of the Zenodo zip are not."""
    text = str(source_file)
    member = text.split("!")[-1]
    return Path(member).name.lower() in _ATLAS_MEMBER_NAMES


def _bird_atlas(src, raw, source_file, source_row, geometry, data_dir):
    """Atlas detection rows: presence/absence per grid square per period."""
    if not _is_atlas_distribution_file(source_file):
        return None
    sci, com = _atlas_species(raw, data_dir)
    low = _lookup_row_maps(raw)
    period = _first_present(low, ("period",))
    season = _first_present(low, ("season",)).upper()
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="distribution_summary",
        geometry=geometry, data_dir=data_dir,
        quantity_type="detection_or_distribution",
        basis_of_record=_SEASON_BASIS.get(season, "atlas_survey"),
    )
    if sci and not rec.get("scientific_name"):
        rec["scientific_name"] = sci
    if com and not rec.get("common_name"):
        rec["common_name"] = com
    # n_tenkms counts occupied 10 km squares — a distribution extent, never a
    # bird count.
    n_tenkms = common.maybe_float(_first_present(
        low, ("ntenkms", "n10kmsquares", "tenkmsquares")))
    if n_tenkms != "":
        rec["quantity"] = n_tenkms
        rec["quantity_type"] = "occupied_10km_squares"
    # The atlas period (e.g. '1968-72') is the meaningful event date; a bare
    # season letter alone is not.
    if period:
        rec["event_date"] = period
    status = _first_present(low, ("status", "atlasstatus"))
    if status:
        rec["occurrence_status"] = status
    # Atlas cells are generalised squares; keep the source grid extent.
    grid = common.pick(raw, "grid_reference")
    if grid and not rec.get("grid_reference"):
        rec["grid_reference"] = grid
    return rec


_INDEX_VALUE_KEYS = ("indexvalue", "smoothedtrendvalue")
_CHANGE_VALUE_KEYS = ("changeestimate",)


def _first_low(raw, keys):
    low = _lookup_row_maps(raw)
    for k in keys:
        v = low.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _webs_index_or_trend(src, raw, source_file, source_row, geometry, data_dir):
    """WeBS/GSMP national index and trend table rows (waterbirds_index_data /
    waterbirds_change_data CSVs). ``SPECIES_NAME``/``POPULATION_NAME`` hold
    common names — there is no scientific name in these files."""
    low = _lookup_row_maps(raw)
    if "attribute" in low:
        return None  # indices/trends metadata key-value file, not records
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="population_index",
        basis_of_record=common.pick(raw, "basis")
        or _first_low(raw, ("sourcescheme",)) or "wetland_bird_survey",
    )
    species_name = _first_low(raw, ("speciesname", "populationname"))
    if species_name:
        rec["common_name"] = species_name
        rec["scientific_name"] = ""
    country = _first_low(raw, ("country",))
    if country:
        rec["sampling_effort"] = rec["sampling_effort"] or f"country={country}"
    index_value = _first_low(raw, _INDEX_VALUE_KEYS)
    change_value = _first_low(raw, _CHANGE_VALUE_KEYS)
    year_full = _first_low(raw, ("websyearfull", "yearendfull", "reportyear"))
    year_start = _first_low(raw, ("yearstartfull",))
    if year_start:
        rec["event_date_start"] = year_start
    if year_full:
        rec["event_date"] = year_full
        if not rec.get("event_date_end"):
            rec["event_date_end"] = year_full
    if change_value != "":
        rec["quantity"] = change_value
        rec["quantity_type"] = "population_trend_percent"
    elif index_value != "":
        rec["quantity"] = index_value
        rec["quantity_type"] = "population_index"
    return rec


def _webs_annual(src, raw, source_file, source_row, geometry, data_dir):
    """Public annual peak/site totals — aggregate survey metrics."""
    low = _lookup_row_maps(raw)
    if _INDEX_VALUE_KEYS[0] in low or _CHANGE_VALUE_KEYS[0] in low \
            or ("metricname" in low and "speciesname" in low) \
            or ("attribute" in low and "value" in low):
        return _webs_index_or_trend(src, raw, source_file, source_row,
                                    geometry, data_dir)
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
