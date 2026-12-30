"""England butterfly transect survey: evidence-traceability prototype."""
from pathlib import Path

from ..base import SurveyModule
from .. import prototype as p

CFG = {
    "prefix": "BFT",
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
    method="Butterfly transect count",
    taxa=("Lepidoptera",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "butterfly_transects.yaml",
    tables=(p.survey_table(), RECORD),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    taxon_pattern=r"butterflies?|lepidoptera",
    geo_layers=("boundary", "transects", "habitats"),
    agent_context=(
        "Evidence is visits and butterfly counts per species. A count is "
        "what was seen on that transect walk on that date only; a species "
        "absent from the counts was not recorded, which is not proof it "
        "is absent from the site."),
    guidance_sources=({"title": "Butterfly Conservation",
                       "url": "https://butterfly-conservation.org/",
                       "encoded": False},),
    generic_query_terms=frozenset({"butterfly", "butterflies"}),
)
