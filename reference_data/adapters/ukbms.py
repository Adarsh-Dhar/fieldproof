"""UKBMS (UK Butterfly Monitoring Scheme) source adapters.

Covers the EIDC published site-location and site-index files plus the
GBIF-downloaded Darwin Core occurrence archive. Site indices are relative
abundance indicators — they are emitted as ``survey_metric`` rows with
``quantity_type=relative_abundance_index`` and are never converted into
butterfly counts.
"""
from __future__ import annotations

from . import common

# source_id -> handler
_HANDLERS = {}


def _site_reference(src, raw, source_file, source_row, geometry, data_dir):
    """Transect/site metadata rows (site locations datasets)."""
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="monitoring_site",
        geometry=geometry, data_dir=data_dir,
        occurrence_status=common.pick(raw, "status") or "site_reference",
        basis_of_record=common.pick(raw, "basis") or "monitoring_site",
        quantity_type="site_reference",
    )
    # Survey effort/extent where the source supplies transect dimensions.
    effort = []
    for label, keys in (("length_m", ("Length", "TRANSECT_LENGTH_M", "length_m", "SITE_LENGTH_M")),
                        ("sections", ("N_sections", "N_SECTIONS", "n_sections")),
                        ("years", ("N_yrs_surveyed", "N_YEARS", "years_surveyed"))):
        for k in keys:
            v = raw.get(k)
            if v not in (None, ""):
                effort.append(f"{label}={v}")
                break
    if effort:
        composed = "; ".join(effort)
        existing = rec.get("sampling_effort") or ""
        rec["sampling_effort"] = composed if not existing else f"{composed}; {existing}"
    # Monitoring window from first/last surveyed year when present.
    first = raw.get("First_year_surveyed") or raw.get("FIRST_YEAR") or ""
    last = raw.get("Last_year_surveyed") or raw.get("LAST_YEAR") or ""
    if first and last and not rec.get("event_date"):
        rec["event_date"] = f"{first}-{last}"
    # Site rows are not taxon occurrences; keep species fields only when the
    # source genuinely supplies them.
    if not common.pick(raw, "scientific_name"):
        rec["record_kind"] = "monitoring_site"
    return rec


def _site_index(src, raw, source_file, source_row, geometry, data_dir):
    """Relative abundance index rows — a metric, not a count."""
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="survey_metric",
        geometry=geometry, data_dir=data_dir,
        quantity_type="relative_abundance_index",
        basis_of_record=common.pick(raw, "basis") or "monitoring_index",
    )
    # Index values are dimensionless relative abundances; if the source gave
    # no explicit quantity, leave it blank rather than fabricating one.
    if rec.get("quantity") == "":
        for key in ("INDEX_VALUE", "SITE_INDEX", "INDEX", "YEAR_INDEX"):
            v = common.maybe_float(raw.get(key))
            if v != "":
                rec["quantity"] = v
                break
    return rec


def _occurrence(src, raw, source_file, source_row, geometry, data_dir):
    """Darwin Core occurrence rows from the GBIF UKBMS archive."""
    # GBIF/DwC uses organismQuantity + organismQuantityType; preserve the
    # source's own unit and only fall back to a generic label when a count
    # exists without a type.
    oqt = (raw.get("organismQuantityType") or raw.get("ORGANISMQUANTITYTYPE")
           or "").strip()
    has_qty = common.maybe_float(common.pick(raw, "quantity")) != ""
    qty_type = oqt or common.pick(raw, "quantity_type") or ("occurrence" if has_qty else "")
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="occurrence",
        geometry=geometry, data_dir=data_dir,
        quantity_type=qty_type,
    )
    return rec


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    handler = _HANDLERS.get(src.get("id"))
    if handler is None:
        # Fall back by data_kind for unlisted UKBMS sources.
        kind = src.get("data_kind", "")
        if "index" in kind:
            handler = _site_index
        elif "site" in kind or "transect" in kind and "occurrence" not in kind:
            handler = _site_reference
        else:
            handler = _occurrence
    return handler(src, raw, source_file, source_row, geometry, data_dir)


_HANDLERS.update({
    "ukbms_site_locations_2024": _site_reference,
    "ukbms_site_indices_2024": _site_index,
    "ukbms_butterfly_site_locations_2021": _site_reference,
    "ukbms_butterfly_occurrence_records": _occurrence,
})
