"""England otter survey: evidence-traceability prototype."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _weather_doc(run):
    """Otter sign surveys should record survey conditions.

    Source: Natural England 'Otters: advice for making planning decisions'
    (England standing advice). Otter survey timing and conditions are
    weather-dependent; the exact section is pending ecologist confirmation
    (see otters.yaml OTT-WEATHER-DOC). NatureScot's otter survey guidance
    applies to Scotland only and is deliberately not used for this
    England module.
    """
    if records(run, "weather") or any(
            c.val(v, "conditions") or c.val(v, "weather_notes")
            for v in records(run, "survey")):
        return []
    return [checks.review("methodology", "OTT-WEATHER-DOC", "report",
                          "medium",
                          "survey conditions are recorded; otter sign "
                          "surveys should document weather (England "
                          "standing advice: survey conditions matter for "
                          "sign detection)")]


CFG = {
    "prefix": "OTT",
    "extra_checks": {"methodology": _weather_doc},
    "unit": {"kind": "reach", "label": "reach"},
    "record": {
        "kind": "sign", "filename": "field_signs.csv",
        "unit_fk": "reach_id", "visit_fk": "visit_id",
        "date_field": "observed_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("sign_type", "species")},
    "taxon": {"mode": "known", "field": "species", "known": ("Lutra lutra",)},
    "report_docs": {
        "REPORT-EVIDENCE": ("the type of field sign recorded",
                            ("field sign", "spraint", "sign type")),
    },
}

UNIT = p.table("reach", "reaches.csv", {"id"}, {
    "id": ("reach_id", "id", "watercourse_id"),
    "watercourse": ("watercourse", "watercourse_name", "river"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("sign", "field_signs.csv",
                 {"id", "reach_id", "visit_id", "observed_at"}, {
                     "id": ("sign_id", "id"),
                     "reach_id": ("reach_id", "watercourse_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "observed_at": ("observed_at", "date", "datetime",
                                     "recorded_at"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "sign_type": ("sign_type", "sign", "signs_recorded",
                                   "evidence_type"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name")})

MODULE = SurveyModule(
    id="england.otter_survey",
    display_name="Otter survey",
    survey_type="OTTER_SURVEY",
    method="Otter survey (field signs and observation)",
    taxa=("Lutra lutra",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "otters.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"otters?|lutra",
    geo_layers=("boundary", "reaches", "habitats"),
    agent_context=(
        "Evidence is reaches, visits and field-sign records (spraints, "
        "footprints, holts). A sign shows otter presence in that reach on "
        "that occasion only; an unsigned reach is a non-detection, not "
        "proof otters are absent."),
    guidance_sources=(
        {"title": "Natural England: otters (standing advice, England)",
         "url": "https://www.gov.uk/guidance/otters-advice-for-making-planning-decisions",
         "encoded": True},
        {"title": "PTES otter monitoring",
         "url": "https://ptes.org/",
         "encoded": False},),
    generic_query_terms=frozenset({"otter", "otters"}),
)
