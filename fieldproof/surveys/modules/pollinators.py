"""England pollinator survey: evidence-traceability prototype."""
from pathlib import Path

from ..base import SurveyModule
from .. import prototype as p

CFG = {
    "prefix": "POL",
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
    display_name="Pollinator survey",
    survey_type="POLLINATOR_SURVEY",
    method="Pollinator survey (insect counts on flowers)",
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
    guidance_sources=({"title": "UK National Pollinator Strategy",
                       "url": "https://www.gov.uk/government/publications/the-national-pollinator-strategy",
                       "encoded": False},),
    generic_query_terms=frozenset({"pollinator", "pollinators", "bee",
                                    "bees", "hoverfly", "hoverflies"}),
)
