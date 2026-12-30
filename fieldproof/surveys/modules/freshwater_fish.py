"""England freshwater fish survey: evidence-traceability prototype."""
from pathlib import Path

from ..base import SurveyModule
from .. import prototype as p

CFG = {
    "prefix": "FISH",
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
                      "life_stage": ("life_stage", "size_class")})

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
    guidance_sources=({"title": "Environment Agency",
                       "url": "https://www.gov.uk/government/organisations/environment-agency",
                       "encoded": False},),
    generic_query_terms=frozenset({"fish", "freshwater fish"}),
)
