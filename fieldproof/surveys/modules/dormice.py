"""England dormouse nest-tube survey: evidence-traceability prototype."""
from pathlib import Path

from ..base import SurveyModule
from .. import prototype as p

CFG = {
    "prefix": "DOR",
    "unit": {"kind": "nest_box", "label": "nest box",
             "established": "installed_at"},
    "record": {
        "kind": "tube_check", "filename": "tube_checks.csv",
        "unit_fk": "box_id", "visit_fk": "visit_id",
        "date_field": "checked_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("species", "result")},
    "taxon": {"mode": "known", "field": "species",
              "known": ("Muscardinus avellanarius",)},
    "report_docs": {
        "REPORT-NUTS": ("whether nut searches or other methods were used",
                        ("nut search", "nut", "search effort")),
    },
}

UNIT = p.table("nest_box", "nest_boxes.csv", {"id"}, {
    "id": ("box_id", "nest_box_id", "id"),
    "box_type": ("box_type", "type"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "installed_at": ("installed_at", "deployed_at", "put_out"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("tube_check", "tube_checks.csv",
                 {"id", "box_id", "visit_id", "checked_at"}, {
                     "id": ("check_id", "id"),
                     "box_id": ("box_id", "nest_box_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "checked_at": ("checked_at", "check_date", "date"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "result": ("result", "outcome", "finding"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name")})

MODULE = SurveyModule(
    id="england.dormouse_nest_tube",
    display_name="Dormouse nest-tube survey",
    survey_type="DORMOUSE_NT",
    method="Dormouse nest-tube checks and nut searches",
    taxa=("Muscardinus avellanarius",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "dormice.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"dormice|hazel dormice?|muscardinus",
    geo_layers=("boundary", "nest_boxes", "habitats"),
    agent_context=(
        "Evidence is nest boxes, visits and tube checks. A nest or animal "
        "in a tube is a detection on that check only; an empty tube is a "
        "non-detection on that occasion, not proof dormice are absent. "
        "Nut searches are a different method and are not interchangeable "
        "with tube checks."),
    guidance_sources=({"title": "PTES dormouse monitoring",
                       "url": "https://ptes.org/",
                       "encoded": False},),
    generic_query_terms=frozenset({"dormouse", "dormice"}),
)
