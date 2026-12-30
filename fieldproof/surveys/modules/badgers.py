"""England badger sett survey: evidence-traceability prototype."""
from pathlib import Path

from ..base import SurveyModule
from .. import prototype as p

CFG = {
    "prefix": "BDG",
    "unit": {"kind": "sett", "label": "sett", "established": "established_at"},
    "record": {
        "kind": "sett_check", "filename": "sett_checks.csv",
        "unit_fk": "sett_id", "visit_fk": "visit_id",
        "date_field": "checked_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("sign_type",)},
    "report_docs": {
        "REPORT-EVIDENCE": ("the type of field sign recorded",
                            ("field sign", "sign type", "spoor")),
    },
}

UNIT = p.table("sett", "setts.csv", {"id"}, {
    "id": ("sett_id", "id", "settlement_id"),
    "sett_type": ("sett_type", "type"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "established_at": ("established_at", "first_confirmed", "since"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("sett_check", "sett_checks.csv",
                 {"id", "sett_id", "visit_id", "checked_at"}, {
                     "id": ("check_id", "id"),
                     "sett_id": ("sett_id", "settlement_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "checked_at": ("checked_at", "check_date", "date"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "sign_type": ("sign_type", "signs_recorded",
                                   "evidence_type", "sign")})

MODULE = SurveyModule(
    id="england.badger_sett_survey",
    display_name="Badger sett survey",
    survey_type="BADGER_SETT",
    method="Badger sett survey and field-sign recording",
    taxa=("Meles meles",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "badgers.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"badgers?|meles(?:\s+mel(?:es)?)?",
    geo_layers=("boundary", "setts", "habitats"),
    agent_context=(
        "Evidence is setts, visits and sett checks recording field signs "
        "(spoil, latrines, footprints, bedding). A sign on one visit shows "
        "use on that occasion only; an empty check is a non-detection on "
        "that visit, not proof a sett is disused."),
    guidance_sources=({"title": "Natural England standing advice",
                       "url": "https://www.gov.uk/government/organisations/natural-england",
                       "encoded": False},),
    generic_query_terms=frozenset({"badger", "badgers"}),
)
