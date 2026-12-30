"""England badger sett survey: evidence-traceability prototype."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _bait_marking_window(run):
    """Bait-marking territory surveys: Feb-Apr or Oct-Nov only.

    Source: Natural England standing advice 'Badgers: advice for making
    planning decisions', survey timetable (Table 2). Applies only when the
    recorded method is bait marking; other sett-survey methods are not
    window-restricted by that source.
    """
    out = []
    for v in records(run, "survey"):
        if "bait" not in c.val(v, "method").lower():
            continue
        day = c.parse_date(v.get("survey_date"))
        if day is None:
            continue
        if not ((2 <= day.month <= 4) or (10 <= day.month <= 11)):
            out.append(checks.review(
                "timing", "BDG-BAIT-MARKING-WINDOW", v["id"], "medium",
                f"{v['id']}: bait-marking visit outside the published "
                "windows (Feb-Apr or Oct-Nov, NE standing advice)",
                [v["id"]]))
    return out


def _method_scope(run):
    """Visit methods must be recognisable sett-survey methods.

    NE standing advice requires surveys to identify setts and field
    signs; an unrecognised method cannot be audited against the encoded
    rules, so it is flagged for ecologist review.
    """
    known = ("sett", "sign", "bait", "walkover", "field", "watch")
    out = []
    for v in records(run, "survey"):
        method = c.val(v, "method").lower()
        if method and not any(k in method for k in known):
            out.append(checks.review(
                "methodology", "BDG-METHOD-SCOPE", v["id"], "medium",
                f"{v['id']}: method {c.val(v, 'method')!r} is not a "
                "recognised sett-survey method; confirm it is within the "
                "scope of this rulebook", [v["id"]]))
    return out


def _sett_classification(run):
    """Impact assessment needs each sett classified (e.g. main, annexe,
    satellite); an unclassified sett cannot be assessed. Recorded
    sett_type is required evidence — absence is a review item."""
    return [checks.review(
                "methodology", "BDG-SETT-TYPE", s["id"], "medium",
                f"{s['id']}: sett type not recorded; sett classification "
                "is needed to assess development effects on badgers",
                [s["id"]])
            for s in records(run, "sett") if not c.val(s, "sett_type")]


CFG = {
    "prefix": "BDG",
    "extra_checks": {"timing": _bait_marking_window,
                     "methodology": (
                         lambda run: _method_scope(run)
                         + _sett_classification(run))},
    "not_assessed": ("BDG-PROTOCOL-NOT-ASSESSED: bait-marking territory "
                     "mapping effort detail is not recorded in the "
                     "evidence schema"),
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
        "REPORT-EFFORT": ("survey effort, conditions or authorisation",
                          ("effort", "conditions", "weather", "licence",
                           "authorisation")),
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
    protocol_rules_encoded=True,
    taxon_pattern=r"badgers?|meles(?:\s+mel(?:es)?)?",
    geo_layers=("boundary", "setts", "habitats"),
    agent_context=(
        "Evidence is setts, visits and sett checks recording field signs "
        "(spoil, latrines, footprints, bedding). A sign on one visit shows "
        "use on that occasion only; an empty check is a non-detection on "
        "that visit, not proof a sett is disused."),
    guidance_sources=(
        {"title": "Natural England standing advice: badgers",
         "url": "https://www.gov.uk/guidance/badgers-advice-for-making-planning-decisions",
         "encoded": True},),
    generic_query_terms=frozenset({"badger", "badgers"}),
)
