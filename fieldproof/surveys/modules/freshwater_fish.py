"""England freshwater fish survey: evidence-traceability prototype."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p

# Genera treated as salmonids for the EA electric-fishing temperature limit.
SALMONID_GENERA = {"salmo", "salvelinus", "coregonus", "thymallus"}


def _water_temperature(run):
    """EA electric-fishing SOP: avoid extremes of water temperature.

    Maximum water temperature 20C for coarse fish, 18C for salmonids
    (EA electrofishing SOP, SD22). Only evaluated for records whose method
    is electric fishing; other methods have no encoded temperature rule.
    """
    out = []
    for r in records(run, "record"):
        if "electric" not in c.val(r, "method").lower():
            continue
        temp = checks.number(r.get("water_temperature"))
        if temp is None:
            out.append(checks.review(
                "methodology", "FISH-WATER-TEMP", r["id"], "medium",
                f"{r['id']}: electric-fishing record has no water "
                "temperature; EA guidance sets maxima (18C salmonids, "
                "20C coarse)", [r["id"]]))
            continue
        genus = c.val(r, "species").split(" ", 1)[0].lower()
        limit = 18 if genus in SALMONID_GENERA else 20
        if temp > limit:
            out.append(checks.finding(
                "methodology", "FISH-WATER-TEMP", r["id"], "high",
                f"{r['id']}: water temperature {temp:g}C exceeds the EA "
                f"{limit}C limit for {'salmonids' if limit == 18 else 'coarse fish'}",
                [r["id"]]))
    return out


CFG = {
    "prefix": "FISH",
    "extra_checks": {"methodology": _water_temperature},
    "unit": {"kind": "waterbody", "label": "waterbody"},
    "record": {
        "kind": "record", "filename": "fish_records.csv",
        "unit_fk": "waterbody_id", "visit_fk": "visit_id",
        "date_field": "sampled_at",
        "count_field": "count",
        "doc_fields": ("observer", "method"),
    },
    "presence": {"fields": ("species",)},
    "taxon": {"mode": "binomial", "field": "species"},
    "report_docs": {
        "REPORT-EFFORT": ("survey effort such as effort or duration",
                          ("effort", "duration", "person hours")),
    },
}

UNIT = p.table("waterbody", "waterbodies.csv", {"id"}, {
    "id": ("waterbody_id", "id", "site_id"),
    "waterbody_type": ("waterbody_type", "type", "watercourse"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("record", "fish_records.csv",
                 {"id", "waterbody_id", "visit_id", "sampled_at",
                  "species"}, {
                      "id": ("record_id", "id"),
                      "waterbody_id": ("waterbody_id", "site_id"),
                      "visit_id": ("visit_id", "survey_id"),
                      "sampled_at": ("sampled_at", "date", "datetime",
                                     "sample_date"),
                      "observer": ("observer", "surveyor", "observer_id"),
                      "method": ("method", "survey_method"),
                      "species": ("species", "species_scientific_name",
                                  "scientific_name", "taxon"),
                      "count": ("count", "total", "individuals"),
                      "life_stage": ("life_stage", "size_class"),
                      "water_temperature": ("water_temperature",
                                            "water_temp", "temperature")})

MODULE = SurveyModule(
    id="england.freshwater_fish_survey",
    display_name="Freshwater fish survey",
    survey_type="FRESHWATER_FISH",
    method="Freshwater fish survey (netting, trapping or observation)",
    taxa=("Freshwater fish",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "freshwater_fish.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"fish|freshwater fish",
    geo_layers=("boundary", "waterbodies", "habitats"),
    agent_context=(
        "Evidence is waterbodies, visits and fish records per species. A "
        "record shows that species in that waterbody on that occasion "
        "only; a species not recorded was not detected, which is not "
        "proof of absence. Catchability differs between methods."),
    guidance_sources=(
        {"title": "Environment Agency electrofishing SOP (SD22)",
         "url": "https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/806271/EA_electrofishing_SOP.pdf",
         "encoded": True},),
    generic_query_terms=frozenset({"fish", "freshwater fish"}),
)
