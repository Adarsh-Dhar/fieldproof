"""England water vole survey: evidence-traceability prototype."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _is_nwvmp(run_method: str) -> bool:
    """True only when the recorded method is PTES NWVMP programme
    monitoring — the 15 Apr-15 Jun window is programme-specific and must
    not be applied to general development-survey water vole work."""
    m = (run_method or "").lower()
    return "nwvmp" in m or "monitoring programme" in m \
        or "monitoring program" in m


def _survey_window(run):
    """PTES NWVMP standard survey window: 15 April - 15 June.

    Programme-specific window; applies ONLY to visits whose recorded
    method selects NWVMP monitoring. Other water vole survey purposes are
    not window-restricted by this source (Natural England standing advice
    gives mid-April to September for planning surveys).
    """
    out = []
    for v in records(run, "survey"):
        if not _is_nwvmp(c.val(v, "method")):
            continue
        day = c.parse_date(v.get("survey_date"))
        if day is None:
            continue
        start = (day.month == 4 and day.day >= 15) or day.month == 5 \
            or (day.month == 6 and day.day <= 15)
        if not start:
            out.append(checks.review(
                "methodology", "WVO-SURVEY-WINDOW", v["id"], "medium",
                f"{v['id']}: visit outside the PTES NWVMP survey window "
                "(15 April - 15 June); confirm the survey purpose allows "
                "it", [v["id"]]))
    return out


CFG = {
    "prefix": "WVO",
    "extra_checks": {"methodology": _survey_window},
    "unit": {"kind": "reach", "label": "reach"},
    "record": {
        "kind": "observation", "filename": "vole_observations.csv",
        "unit_fk": "reach_id", "visit_fk": "visit_id",
        "date_field": "observed_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("species", "sign_type")},
    "taxon": {"mode": "known", "field": "species",
              "known": ("Arvicola amphibius",)},
    "report_docs": {
        "REPORT-EVIDENCE": ("the type of field sign recorded",
                            ("field sign", "latrine", "sign type")),
    },
}

UNIT = p.table("reach", "reaches.csv", {"id"}, {
    "id": ("reach_id", "id", "watercourse_id"),
    "watercourse": ("watercourse", "watercourse_name", "river"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("observation", "vole_observations.csv",
                 {"id", "reach_id", "visit_id", "observed_at"}, {
                     "id": ("observation_id", "id"),
                     "reach_id": ("reach_id", "watercourse_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "observed_at": ("observed_at", "date", "datetime",
                                     "recorded_at"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "sign_type": ("sign_type", "sign", "signs_recorded",
                                   "evidence_type"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name"),
                     "lat": ("lat", "latitude"),
                     "lon": ("lon", "longitude", "lng")})

MODULE = SurveyModule(
    id="england.water_vole_survey",
    display_name="Water vole survey",
    survey_type="WATER_VOLE",
    method="Water vole survey (field signs and observation)",
    taxa=("Arvicola amphibius",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "water_voles.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"water voles?|arvicola",
    geo_layers=("boundary", "reaches", "habitats"),
    agent_context=(
        "Evidence is reaches, visits and observation records of water "
        "voles or their field signs (latrines, burrows, grazing). A sign "
        "shows use of that reach on that occasion only; an unsigned reach "
        "is a non-detection, not proof water voles are absent."),
    guidance_sources=(
        {"title": "Natural England: water voles (standing advice)",
         "url": "https://www.gov.uk/guidance/water-voles-advice-for-making-planning-decisions",
         "encoded": False},
        {"title": "PTES National Water Vole Monitoring Programme "
                   "(programme-specific method only)",
         "url": "https://ptes.org/get-involved/surveys/countryside/national-water-vole-monitoring-programme/",
         "encoded": True},),
    generic_query_terms=frozenset({"water vole", "water voles",
                                    "voles"}),
)
