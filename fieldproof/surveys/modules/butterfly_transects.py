"""England UKBMS butterfly transect survey.

Scope: standard UKBMS-style transect counts only (weekly counts along a
fixed route through the April-September core season). Casual or
single-species flight-period transects are a different method and are out
of scope until separately specified.
"""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _season(run):
    """UKBMS main transect season runs April-September.

    Source: UKBMS G2 transect field guidance (26 weekly counts from early
    April to end of September). Out-of-season visits are flagged for
    review, not failed — single-species or ad-hoc programmes differ.
    """
    out = []
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None and not (4 <= day.month <= 9):
            out.append(checks.review(
                "methodology", "BFT-SEASON", v["id"], "medium",
                f"{v['id']}: visit outside the UKBMS main transect season "
                "(April-September); confirm the survey purpose allows it",
                [v["id"]]))
    return out


def _visit_frequency(run):
    """UKBMS G2: counts are weekly; gaps reduce data quality.

    Flagged for review only — single-visit and ad-hoc programmes are not
    UKBMS monitoring and legitimately differ.
    """
    days = sorted({c.parse_date(v.get("survey_date"))
                   for v in records(run, "survey")}
                  - {None})
    out = []
    for a, b in zip(days, days[1:]):
        if (b - a).days > 14:
            out.append(checks.review(
                "methodology", "BFT-VISIT-FREQUENCY", "site", "medium",
                f"Visits on {a} and {b} are {(b - a).days} days apart; "
                "UKBMS transect counts are weekly — confirm the survey "
                "design", [v["id"] for v in records(run, "survey")
                           if c.parse_date(v.get("survey_date")) in
                           (a, b)]))
            break
    return out


def _weather(run):
    """UKBMS G1 recorder guidance: transect walks only in warm, bright
    weather — minimum criteria 13-17C with at least 60% sunshine, or over
    17C and not raining. Temperature is read from a structured field or
    parsed from the recorded conditions text; unrecorded or unsuitable
    weather is a review item, never an automatic failure.
    """
    out = []
    for v in records(run, "survey"):
        text = c.conditions_text(v)
        temp = c.record_temperature(run, v)
        raining = bool(c.WET_RE.search(text))
        if raining:
            out.append(checks.review(
                "methodology", "BFT-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: conditions report rain; UKBMS counts should "
                "not be made in the rain", [v["id"]]))
            continue
        if temp is None:
            out.append(checks.review(
                "methodology", "BFT-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: no temperature recorded; UKBMS criteria need "
                "13C+ with sunshine or over 17C", [v["id"]]))
        elif temp < 13:
            out.append(checks.review(
                "methodology", "BFT-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: temperature {temp:g}C is below the UKBMS "
                "13C minimum for transect counts", [v["id"]]))
        elif temp <= 17 and not c.SUNNY_RE.search(text):
            out.append(checks.review(
                "methodology", "BFT-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: {temp:g}C without recorded sunshine; UKBMS "
                "criteria need at least 60% sunshine at 13-17C",
                [v["id"]]))
    return out


def _methodology(run):
    return _season(run) + _visit_frequency(run) + _weather(run) \
        + c.conditions_recorded(run, "BFT-WEATHER")


CFG = {
    "prefix": "BFT",
    "extra_checks": {"methodology": _methodology},
    "not_assessed": ("BFT-PROTOCOL-NOT-ASSESSED: per-section counts and "
                     "the transect recording width are not recorded per "
                     "visit in the evidence schema"),
    "survey": True,
    "record": {
        "kind": "count", "filename": "butterfly_counts.csv",
        "visit_fk": "visit_id", "date_field": "datetime",
        "count_field": "count",
        "dedupe": True,
        "dedupe_fields": ("visit_id", "species", "datetime", "count",
                          "count_type"),
        "doc_fields": ("count_type", "observer", "method"),
        "doc_severity": "high",
    },
    "presence": {"fields": ("species",)},
    "taxon": {"mode": "binomial", "field": "species"},
    "report_docs": {
        "REPORT-ROUTE": ("the transect route and its completion",
                         ("transect", "route")),
        "REPORT-ENVIRONMENT": ("weather and survey conditions",
                               ("weather", "conditions")),
        "REPORT-EFFORT": ("the transect recording width or section order",
                          ("width", "section", "recording")),
    },
}

RECORD = p.table("count", "butterfly_counts.csv",
                 {"id", "visit_id", "species", "count", "datetime"}, {
                     "id": ("count_id", "observation_id", "id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name"),
                     "count": ("count", "total", "individuals"),
                     "datetime": ("datetime", "observed_at", "date_time"),
                     "count_type": ("count_type", "count_category"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "method": ("method", "survey_method")})

MODULE = SurveyModule(
    id="england.butterfly_transect",
    display_name="Butterfly transect survey",
    survey_type="BUTTERFLY_TRANSECT",
    method="UKBMS butterfly transect count",
    taxa=("Lepidoptera",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "butterfly_transects.yaml",
    tables=(p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"butterflies?|lepidoptera",
    geo_layers=("boundary", "transects", "habitats"),
    agent_context=(
        "Evidence is visits and butterfly counts per species. A count is "
        "what was seen on that transect walk on that date only; a species "
        "absent from the counts was not recorded, which is not proof it "
        "is absent from the site."),
    guidance_sources=(
        {"title": "UKBMS G2 Transect field guidance notes",
         "url": "https://ukbms.org/sites/default/files/downloads/UKBMS%20G2%20Transect%20field%20guidance%20%20notes.pdf",
         "encoded": True},
        {"title": "Butterfly Conservation",
         "url": "https://butterfly-conservation.org/",
         "encoded": False},),
    generic_query_terms=frozenset({"butterfly", "butterflies"}),
)
