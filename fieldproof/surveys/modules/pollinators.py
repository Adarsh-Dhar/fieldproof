"""England pollinator survey: evidence-traceability prototype.

Scope: UKPoMS Flower-Insect Timed Count (FIT Count) only — a 10-minute
count of insects on a marked 50x50 cm patch of a target flower during
April-September. Pan-trap, transect and other pollinator survey methods
are NOT covered and need separate modules.
"""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _fit_window(run):
    """UK PoMS Flower-Insect Timed Counts run 1 April - 30 September.

    Source: UKPoMS FIT Count survey guidance v7. The temperature limits
    (13C sunny / 15C cloudy) cannot be checked: the evidence schema does
    not record temperature or cloud, so they remain not assessed.
    """
    out = []
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None and not (4, 1) <= (day.month, day.day) <= (9, 30):
            out.append(checks.review(
                "methodology", "POL-FIT-WINDOW", v["id"], "medium",
                f"{v['id']}: visit outside the UK PoMS FIT count window "
                "(1 April - 30 September); confirm the survey purpose "
                "allows it", [v["id"]]))
    return out


CFG = {
    "prefix": "POL",
    "extra_checks": {"methodology": _fit_window},
    "survey": True,
    "record": {
        "kind": "observation", "filename": "pollinator_observations.csv",
        "visit_fk": "visit_id", "date_field": "datetime",
        "count_field": "count",
        "dedupe": True,
        "dedupe_fields": ("visit_id", "species", "datetime", "count",
                          "count_type", "substrate"),
        "doc_fields": ("count_type", "observer", "substrate"),
    },
    "presence": {"fields": ("species",)},
    "taxon": {"mode": "binomial", "field": "species"},
    "report_docs": {
        "REPORT-SUBSTRATE": ("the flowers or substrates surveyed",
                             ("flower", "substrate", "forage")),
    },
}

RECORD = p.table("observation", "pollinator_observations.csv",
                 {"id", "visit_id", "species", "count", "datetime"}, {
                     "id": ("observation_id", "id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name", "taxon"),
                     "count": ("count", "total", "individuals"),
                     "datetime": ("datetime", "observed_at", "date_time"),
                     "count_type": ("count_type", "count_category"),
                     "substrate": ("substrate", "flower", "visited_plant"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "method": ("method", "survey_method")})

MODULE = SurveyModule(
    id="england.pollinator_survey",
    display_name="Pollinator FIT Count survey (UKPoMS)",
    survey_type="POLLINATOR_SURVEY",
    method="UKPoMS Flower-Insect Timed Count (FIT Count)",
    taxa=("Pollinators",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "pollinators.yaml",
    tables=(p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"pollinators?|bees?|hoverflies?|apidae|syrphidae",
    geo_layers=("boundary", "survey_points", "habitats"),
    agent_context=(
        "Evidence is visits and pollinator observations with counts per "
        "species and substrate. A record shows pollinators on that "
        "substrate during that visit only; pollinators not recorded were "
        "not seen, which is not proof of absence."),
    guidance_sources=(
        {"title": "UKPoMS FIT Count survey guidance v7 "
                   "(Flower-Insect Timed Count)",
         "url": "https://ukpoms.org.uk/sites/default/files/pdf/FIT%20Count%20survey%20guidance%20v7.pdf",
         "encoded": True},
        {"title": "UKPoMS FIT Count Quick Guide",
         "url": "https://ukpoms.org.uk/sites/default/files/pdf/UKPoMS-FIT-Count-Guide-CMYK.pdf",
         "encoded": False},
        {"title": "UK National Pollinator Strategy",
         "url": "https://www.gov.uk/government/publications/the-national-pollinator-strategy",
         "encoded": False},),
    generic_query_terms=frozenset({"pollinator", "pollinators", "bee",
                                    "bees", "hoverfly", "hoverflies"}),
)
