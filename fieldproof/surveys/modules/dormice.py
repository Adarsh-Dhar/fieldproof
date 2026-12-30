"""England dormouse nest-device survey: evidence-traceability prototype.

Scope: checks of nest tubes / nest boxes as recorded in nest_boxes.csv.
The device type must be distinguishable; footprint tunnels and nut
searches are different methods and out of scope.
"""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _active_season(run):
    """PTES: dormouse surveys should run in the active season May-Oct."""
    out = []
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None and not (5 <= day.month <= 10):
            out.append(checks.review(
                "methodology", "DOR-ACTIVE-SEASON", v["id"], "medium",
                f"{v['id']}: visit outside the dormouse active season "
                "(May-Oct, PTES guidance)", [v["id"]]))
    return out


def _tube_count(run):
    """Dormouse Conservation Handbook: at least ~50 tubes to sample a site."""
    n = len(records(run, "nest_box"))
    if n and n < 50:
        return [checks.review(
            "methodology", "DOR-TUBE-COUNT", "site", "medium",
            f"{n} nest tube(s) deployed; the Dormouse Conservation Handbook "
            "recommends at least 50 tubes to sample a site — confirm the "
            "survey design is proportionate", [])]
    return []


def _check_interval(run):
    """PTES standardised surveys visit devices about every two weeks.

    Source: PTES 'Surveying dormice in different habitats' — the
    standardised nest-tube survey visits devices every two weeks during
    the active season. Applies per nest box across its recorded checks.
    """
    by_box = {}
    for r in records(run, "tube_check"):
        day = c.parse_date(r.get("checked_at"))
        if day is not None:
            by_box.setdefault(c.val(r, "box_id"), []).append(
                (day, r["id"]))
    out = []
    for box, items in by_box.items():
        days = sorted(d for d, _ in items)
        for a, b in zip(days, days[1:]):
            if (b - a).days > 16:
                ids = [i for d, i in items if d in (a, b)]
                out.append(checks.review(
                    "methodology", "DOR-CHECK-INTERVAL", box, "medium",
                    f"{box}: checks on {a} and {b} are {(b - a).days} days "
                    "apart; PTES standardised surveys visit devices about "
                    "every two weeks — confirm the survey design",
                    ids))
                break
    return out


def _licence(run):
    """PTES: a disturbance licence is needed to check dormouse nest
    tubes and nest boxes. Any visit with recorded tube checks should
    carry a licence reference; absence is a review item."""
    checked_visits = {c.val(r, "visit_id")
                      for r in records(run, "tube_check")}
    visits = {c.src(v): v for v in records(run, "survey")}
    return [checks.review(
                "methodology", "DOR-LICENCE", v["id"], "medium",
                f"{v['id']}: tube checks recorded but no licence or "
                "authorisation reference; PTES guidance requires a "
                "disturbance licence to check dormouse devices",
                [v["id"]])
            for vid, v in visits.items()
            if vid in checked_visits and not c.val(v, "licence_ref")]


CFG = {
    "prefix": "DOR",
    "extra_checks": {"methodology": (
        lambda run: _active_season(run) + _tube_count(run)
        + _check_interval(run) + _licence(run))},
    "not_assessed": ("DOR-PROTOCOL-NOT-ASSESSED: handling of any animals "
                     "found is not recorded in the evidence schema"),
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
        "REPORT-LICENCE": ("licence or authorisation for dormouse survey "
                           "work",
                           ("licence", "authorisation", "disturbance")),
        "REPORT-EFFORT": ("survey effort, such as visit frequency",
                          ("effort", "frequency", "visits")),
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

def _survey_table():
    """Standard visit table plus the licence/authorisation reference that
    PTES guidance requires for checking dormouse devices."""
    return p.table("survey", "survey_visits.csv", {"id", "survey_date"}, {
        "id": ("visit_id", "id", "survey_id"),
        "survey_date": ("visit_date", "survey_date"),
        "surveyor": ("surveyor", "surveyor_id", "observer_id"),
        "method": ("method", "survey_method"),
        "conditions": ("conditions", "weather_notes", "conditions_desc"),
        "licence_ref": ("licence_ref", "licence", "licence_number",
                        "authorisation", "license_ref")})


MODULE = SurveyModule(
    id="england.dormouse_nest_tube",
    display_name="Dormouse nest-tube survey",
    survey_type="DORMOUSE_NT",
    method="Dormouse nest-tube / nest-box device checks",
    taxa=("Muscardinus avellanarius",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "dormice.yaml",
    tables=(UNIT, _survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"dormice|hazel dormice?|muscardinus",
    geo_layers=("boundary", "nest_boxes", "habitats"),
    agent_context=(
        "Evidence is nest boxes, visits and tube checks. A nest or animal "
        "in a tube is a detection on that check only; an empty tube is a "
        "non-detection on that occasion, not proof dormice are absent. "
        "Nut searches are a different method and are not interchangeable "
        "with tube checks."),
    guidance_sources=(
        {"title": "PTES dormouse monitoring / Dormouse Conservation "
                   "Handbook (2025)",
         "url": "https://ptes.org/campaigns/dormice/surveying-and-monitoring-hazel-dormice/",
         "encoded": True},),
    generic_query_terms=frozenset({"dormouse", "dormice"}),
)
