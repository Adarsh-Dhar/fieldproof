"""England breeding bird site survey: evidence-traceability prototype.

Deliberately not the BTO Breeding Bird Survey, which is a national
population-monitoring scheme.
"""
from pathlib import Path

from ... import checks, store
from ...ingest import records
from .. import common as c
from .. import taxonomy
from ..base import SurveyModule, TableSpec


def coverage(run):
    out = c.empty_tables(run, "coverage", "BRD-EVIDENCE-PRESENT", ("survey",))
    out += c.locations(run, "observation", "BRD-LOCATION")
    geo = store.get(run, "meta", "geo") or {}
    if not {"transects", "survey_points"} & set(geo):
        out.append(checks.nodoc("coverage", "BRD-ROUTE-MAP", "site", "medium",
                                "No transects or survey points were supplied"))
    return out


def timing(run):
    return c.visit_dates(run, "BRD-CHRONOLOGY") + c.matches_visit_date(
        run, "BRD-CHRONOLOGY", "observation", "datetime")


def methodology(run):
    out = c.required_values(run, "methodology", "BRD-VISIT-DOC", "survey",
                            ("surveyor", "method"))
    out += c.required_values(run, "methodology", "BRD-COUNT-TYPE",
                             "observation", ("count_type",), "high")
    out += c.report_documents(run, {
        "BRD-REPORT-LIMITATIONS": ("survey limitations",
                                   ("limitation", "constraint", "deviation")),
        "BRD-REPORT-CODES": ("the source of breeding behaviour codes",
                             ("breeding code", "behaviour code", "evidence code")),
        "BRD-REPORT-EFFORT": ("visit duration or other survey effort",
                              ("effort", "duration", "person-hours",
                               "person hours"))})
    out += _visit_effort(run)
    out += _season(run)
    out += c.conditions_recorded(run, "BRD-WEATHER")
    return out + c.protocol_not_assessed(
        "BRD-PROTOCOL-NOT-ASSESSED",
        "visit start times relative to sunrise and any playback use are "
        "not recorded in the evidence schema")


def _season(run):
    """BSG survey planning: the breeding bird survey season is taken to
    run from mid-March until early July in the UK. Species and latitude
    shift detectability, so out-of-window visits are review items, not
    failures.
    """
    out = []
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None and not c.in_window(day, (3, 15), (7, 10)):
            out.append(checks.review(
                "methodology", "BRD-SEASON", v["id"], "medium",
                f"{v['id']}: visit outside the BSG breeding season "
                "(mid-March to early July); confirm the survey objective "
                "allows it", [v["id"]]))
    return out


def _visit_effort(run):
    """Bird Survey Guidelines recommend six breeding-season visits.

    Source: birdsurveyguidelines.org, 'Survey methodology' — six visits is
    the standard recommendation; fewer requires robust justification, so a
    shortfall is a review item, never an automatic failure.
    """
    visits = {}
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None:
            visits.setdefault(day, v["id"])
    if not visits:
        return []
    if len(visits) < 6:
        return [checks.review(
            "methodology", "BRD-VISIT-COUNT", "site", "medium",
            f"{len(visits)} survey visit(s) recorded; Bird Survey "
            "Guidelines recommend six visits for breeding bird surveys "
            "— any shorter programme needs documented justification",
            sorted(visits.values()))]
    return []


def integrity(run):
    out = c.unique_ids(run, "BRD-ID", ("survey", "observation"))
    out += c.links(run, "BRD-LINK", "observation", "survey_id", "survey")
    seen, breeding = {}, []
    for o in records(run, "observation"):
        count = c.val(o, "count")
        if count and not count.isdigit():
            out.append(checks.finding("integrity", "BRD-COUNT", o["id"], "medium",
                       f"{o['id']}: count is not a whole number", [o["id"]]))
        if taxonomy.resolve(c.val(o, "species"))["status"] == "malformed":
            out.append(checks.review("integrity", "BRD-TAXON", o["id"], "low",
                       f"{o['id']}: not a scientific binomial; ecologist to "
                       "verify", [o["id"]]))
        key = tuple(c.val(o, f) for f in (
            "survey_id", "species", "datetime", "lat", "lon", "count",
            "count_type", "detection_type"))
        if key in seen:
            out.append(checks.review("integrity", "BRD-DUPLICATE", o["id"], "low",
                       f"{o['id']} may duplicate {seen[key]}",
                       [o["id"], seen[key]]))
        seen.setdefault(key, o["id"])
        if c.val(o, "breeding_code"):
            breeding.append(o["id"])
    if breeding:
        out.append(checks.review("integrity", "BRD-BREEDING-EVIDENCE", "site",
                   "critical", f"{len(breeding)} record(s) carry a breeding or "
                   "behaviour code; negative breeding wording must be checked",
                   breeding))
    return out


MODULE = SurveyModule(
    id="england.breeding_bird_site_survey",
    display_name="Breeding bird site survey",
    survey_type="BREEDING_BIRD",
    method="Site-level breeding bird survey",
    taxa=("Aves",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "breeding_birds.yaml",
    tables=(
        TableSpec("survey", "survey_visits.csv",
                  frozenset({"id", "survey_date"}),
                  {"id": ("visit_id", "id"),
                   "survey_date": ("visit_date", "survey_date"),
                   "surveyor": ("surveyor", "observer_id", "surveyor_id")}),
        TableSpec("observation", "bird_observations.csv",
                  frozenset({"id", "survey_id", "species"}),
                  {"id": ("observation_id", "id"),
                   "survey_id": ("visit_id", "survey_id"),
                   "species": ("species_scientific_name", "species"),
                   "breeding_code": ("behaviour_or_breeding_code",
                                     "breeding_code"),
                   "lat": ("lat", "latitude"),
                   "lon": ("lon", "longitude", "lng")}),
    ),
    check_functions={"coverage": coverage, "timing": timing,
                     "methodology": methodology, "integrity": integrity},
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"(?:breeding\s+|nesting\s+)?birds?|nests?",
    geo_layers=("boundary", "habitats", "transects", "survey_points"),
    agent_context=(
        "Evidence is visits and bird observations. Individuals, pairs and "
        "territories are different counts. A sighting alone does not show "
        "breeding. National monitoring schemes are not a site survey method."),
    guidance_sources=({"title": "Bird Survey Guidelines - Survey methodology",
                       "url": "https://birdsurveyguidelines.org/methods/survey-method/",
                       "encoded": True},),
    generic_query_terms=frozenset({"bird", "birds", "aves"}),
)
