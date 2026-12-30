"""England breeding bird site survey.

Deliberately not the BTO Breeding Bird Survey, which is a national
population-monitoring scheme.
"""
import re
from pathlib import Path

from ... import checks, store
from ...ingest import records
from .. import common as c
from .. import taxonomy
from ..base import SurveyModule, TableSpec

TIME_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
TRUTHY = {"true", "yes", "y", "1"}


def _hm(value):
    """'HH:MM' -> minutes since midnight; None when blank or malformed."""
    text = str(value or "").strip()
    if not text:
        return None
    if not TIME_RE.match(text):
        return -1
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def coverage(run):
    out = c.empty_tables(run, "coverage", "BRD-EVIDENCE-PRESENT", ("survey",))
    out += c.locations(run, "observation", "BRD-LOCATION")
    geo = store.get(run, "meta", "geo") or {}
    if not {"transects", "survey_points"} & set(geo):
        out.append(checks.nodoc("coverage", "BRD-ROUTE-MAP", "site", "medium",
                                "No transects or survey points were supplied"))
    return out


def timing(run):
    out = c.visit_dates(run, "BRD-CHRONOLOGY") + c.matches_visit_date(
        run, "BRD-CHRONOLOGY", "observation", "datetime")
    out += _visit_timing(run)
    return out


def _visit_timing(run):
    """Sunrise-relative visit timing and playback use.

    Visit start/end times, timezone, recorded sunrise and playback detail
    are optional evidence fields. Format and internal consistency are
    checked deterministically; whether the timing *satisfies* the survey
    protocol is professional judgement — no universal sunrise offset is
    invented here.
    """
    out = []
    meta = store.get(run, "meta", "project") or {}
    site_lat, site_lon = checks.number(meta.get("lat")), \
        checks.number(meta.get("lon"))
    events = records(run, "playback_event")
    by_visit = {}
    for e in events:
        by_visit.setdefault(c.val(e, "visit_id"), []).append(e)
    any_detail = False
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        start, end = _hm(v.get("start_time_local")), \
            _hm(v.get("end_time_local"))
        sunrise = _hm(v.get("sunrise_local"))
        playback = c.val(v, "playback_used").lower() in TRUTHY
        has_times = bool(c.val(v, "start_time_local")
                         or c.val(v, "end_time_local"))
        if has_times or c.val(v, "sunrise_local") \
                or c.val(v, "playback_used") or by_visit.get(c.src(v)):
            any_detail = True
        for field, val_ in (("start_time_local", start),
                            ("end_time_local", end),
                            ("sunrise_local", sunrise)):
            if c.val(v, field) and val_ == -1:
                out.append(checks.review(
                    "timing", "BRD-VISIT-TIME", f"{v['id']}:{field}",
                    "medium",
                    f"{v['id']}: {field} {c.val(v, field)!r} is not a "
                    "valid HH:MM time", [v["id"]]))
        if has_times and not c.val(v, "timezone_name"):
            out.append(checks.review(
                "timing", "BRD-VISIT-TIME", f"{v['id']}:timezone",
                "medium",
                f"{v['id']}: visit times recorded without a timezone; "
                "local times cannot be reconciled", [v["id"]]))
        if start is not None and start >= 0 and end is not None \
                and end >= 0 and end < start:
            out.append(checks.finding(
                "timing", "BRD-CHRONOLOGY", v["id"], "high",
                f"{v['id']}: visit end time precedes its start time",
                [v["id"]]))
        # Reconcile a recorded sunrise against the computed value.
        if sunrise is not None and sunrise >= 0 and day \
                and site_lat is not None and site_lon is not None:
            expected = checks.sunrise(day, site_lat, site_lon)
            exp_min = expected.hour * 60 + expected.minute
            if abs(sunrise - exp_min) > 30:
                out.append(checks.review(
                    "timing", "BRD-SUNRISE", v["id"], "medium",
                    f"{v['id']}: recorded sunrise {sunrise // 60:02d}:"
                    f"{sunrise % 60:02d} differs from the computed "
                    f"{exp_min // 60:02d}:{exp_min % 60:02d} for the "
                    "site and date by more than 30 minutes",
                    [v["id"]]))
        evs = by_visit.get(c.src(v), [])
        if playback and not (evs or c.val(v, "playback_target_species")
                             or c.val(v, "playback_file_ref")):
            out.append(checks.review(
                "timing", "BRD-PLAYBACK", v["id"], "medium",
                f"{v['id']}: playback_used is true but no playback "
                "event, target species or audio reference is recorded",
                [v["id"]]))
        if not playback and evs:
            out.append(checks.review(
                "timing", "BRD-PLAYBACK", v["id"], "medium",
                f"{v['id']}: playback events exist but playback_used is "
                "not true; confirm the records are consistent",
                [e["id"] for e in evs]))
    if not any_detail:
        out.append(checks.review(
            "timing", "BRD-TIME-DOC", "site", "medium",
            "No visit start times relative to sunrise or playback use "
            "are recorded; sunrise-relative timing cannot be assessed"))
    return out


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
        "whether the recorded visit timing and playback use satisfy "
        "the survey protocol's conditions is professional judgement; "
        "no sunrise-offset or playback rule is encoded")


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
    out = c.unique_ids(run, "BRD-ID",
                       ("survey", "observation", "playback_event"))
    out += c.links(run, "BRD-LINK", "observation", "survey_id", "survey")
    out += c.links(run, "BRD-LINK", "playback_event", "visit_id",
                   "survey")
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
                   "surveyor": ("surveyor", "observer_id", "surveyor_id"),
                   "start_time_local": ("start_time_local", "start_time",
                                        "visit_start"),
                   "end_time_local": ("end_time_local", "end_time",
                                      "visit_end"),
                   "timezone_name": ("timezone_name", "timezone",
                                     "tz_name"),
                   "sunrise_local": ("sunrise_local", "sunrise",
                                     "sunrise_time"),
                   "playback_used": ("playback_used", "playback",
                                     "playback_used_flag"),
                   "playback_target_species": (
                       "playback_target_species", "playback_species"),
                   "playback_duration_seconds": (
                       "playback_duration_seconds", "playback_duration"),
                   "playback_protocol_ref": ("playback_protocol_ref",
                                             "playback_protocol"),
                   "playback_file_ref": ("playback_file_ref",
                                         "playback_file", "audio_ref")}),
        TableSpec("playback_event", "playback_events.csv",
                  frozenset({"id", "visit_id"}),
                  {"id": ("playback_event_id", "id"),
                   "visit_id": ("visit_id", "survey_id"),
                   "event_time_local": ("event_time_local", "event_time",
                                        "time_local"),
                   "target_species": ("target_species", "species",
                                      "playback_target_species"),
                   "track_or_audio_ref": ("track_or_audio_ref",
                                          "audio_ref", "track_ref"),
                   "duration_seconds": ("duration_seconds",
                                        "duration_s"),
                   "operator": ("operator", "surveyor", "observer_id"),
                   "notes": ("notes", "note")}, optional=True),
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
