"""England night-time bat walkover: a wrapper around the existing engine.

No NBW logic lives here. Check functions are looked up in checks.CHECKS at
call time so existing tests that patch checks.CHECKS keep working.
"""
from pathlib import Path

from ... import checks
from ..base import SurveyModule, TableSpec


def _delegate(name):
    return lambda run: checks.CHECKS[name](run)


MODULE = SurveyModule(
    id="england.nbw",
    display_name="Night-time Bat Walkover (NBW)",
    survey_type="NBW",
    method="Night-time bat walkover",
    taxa=("Chiroptera",),
    rulebook_path=Path(__file__).parents[2] / "rules.yaml",
    tables=(
        TableSpec("observation", "observations.csv",
                  frozenset({"id", "survey_id", "species", "datetime"})),
        TableSpec("survey", "surveys.csv",
                  frozenset({"id", "survey_date"})),
    ),
    check_functions={n: _delegate(n) for n in
                     ("coverage", "timing", "methodology", "integrity")},
    validation_status="ecologist_review_pending",
    taxon_pattern=r"bats?|chiroptera",
    geo_layers=("boundary", "planned_route", "survey_tracks", "habitats"),
    protocol_rules_encoded=True,
    experimental=False,
    generic_query_terms=frozenset({"bat", "bats", "chiroptera"}),
)
