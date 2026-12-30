"""England pollinator survey: evidence-audit prototype (sourced checks, pending ecologist review).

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


def _fit_weather(run):
    """UKPoMS FIT Count guidance v7: counts are valid at 13C+ in sunny
    conditions or 15C+ in cloudy/overcast conditions; avoid rain and
    strong wind. Temperature is read from a structured field or parsed
    from recorded conditions; unsuitable or unrecorded weather is a
    review item.
    """
    out = []
    for v in records(run, "survey"):
        text = c.conditions_text(v)
        temp = c.record_temperature(run, v)
        if c.WET_RE.search(text) or c.WIND_RE.search(text):
            out.append(checks.review(
                "methodology", "POL-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: conditions report rain or strong wind; "
                "UKPoMS FIT counts should avoid both", [v["id"]]))
            continue
        if temp is None:
            out.append(checks.review(
                "methodology", "POL-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: no temperature recorded; FIT counts need "
                "13C+ (sunny) or 15C+ (cloudy)", [v["id"]]))
        elif temp < 13:
            out.append(checks.review(
                "methodology", "POL-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: temperature {temp:g}C is below the FIT "
                "13C minimum", [v["id"]]))
        elif temp < 15 and c.CLOUDY_RE.search(text) \
                and not c.SUNNY_RE.search(text):
            out.append(checks.review(
                "methodology", "POL-WEATHER-CRITERIA", v["id"], "medium",
                f"{v['id']}: {temp:g}C in cloudy conditions; FIT counts "
                "need 15C+ when it is not sunny", [v["id"]]))
    return out


def _fit_parameters(run):
    """UKPoMS FIT Count: a 10-minute count of insects on a marked
    50x50 cm patch of a target flower. Duration and patch size are
    optional per-observation fields; recorded values that contradict the
    protocol — or their absence across a visit's records — are flagged.
    """
    out = []
    by_visit = {}
    for r in records(run, "observation"):
        by_visit.setdefault(c.val(r, "visit_id"), []).append(r)
    for vid, rows in by_visit.items():
        durations = [checks.number(r.get("duration_min")) for r in rows]
        durations = [d for d in durations if d is not None]
        if not durations:
            out.append(checks.review(
                "methodology", "POL-FIT-DURATION", vid or "site",
                "medium",
                "FIT count duration not recorded; the protocol is a "
                "10-minute count", [rows[0]["id"]]))
        elif any(d != 10 for d in durations):
            out.append(checks.review(
                "methodology", "POL-FIT-DURATION", vid, "medium",
                f"Recorded count durations {sorted(set(durations))} min; "
                "the FIT Count protocol is 10 minutes", [r["id"]
                                                         for r in rows]))
        patches = [c.val(r, "patch_area") for r in rows]
        patches = [p for p in patches if p]
        if not patches:
            out.append(checks.review(
                "methodology", "POL-FIT-PATCH", vid or "site", "medium",
                "FIT count patch size not recorded; the protocol uses a "
                "marked 50x50 cm patch", [rows[0]["id"]]))
        elif any(not _is_fit_patch(p) for p in patches):
            out.append(checks.review(
                "methodology", "POL-FIT-PATCH", vid, "medium",
                f"Recorded patch sizes {sorted(set(patches))} do not "
                "match the 50x50 cm FIT Count patch; confirm the "
                "survey design", [r["id"] for r in rows]))
    return out


def _is_fit_patch(text: str) -> bool:
    """Accept '50x50', '50 x 50 cm', '0.25' m² or '2500' cm² style values."""
    t = text.lower().replace(" ", "")
    if "50x50" in t:
        return True
    try:
        return float(t.rstrip("cm²")) in (0.25, 2500.0)
    except ValueError:
        return False


def _fit_patches(run):
    """FIT Count patch position and floral-unit detail.

    The schema now records each counted patch; observations link to it.
    Internal consistency (links, same-visit, numeric fields, required
    detail) is checked; patch-design adequacy remains professional
    judgement.
    """
    out = []
    patches = {c.val(p, "id"): p for p in records(run, "fit_patch")}
    obs = records(run, "observation")
    for o in obs:
        pid = c.val(o, "patch_id")
        if not pid:
            continue
        patch = patches.get(pid)
        if patch is None:
            continue  # broken FK is reported by _patch_links (integrity)
        if c.val(o, "visit_id") and c.val(patch, "visit_id") \
                and c.val(o, "visit_id") != c.val(patch, "visit_id"):
            out.append(checks.finding(
                "methodology", "POL-PATCH-VISIT", o["id"], "high",
                f"{o['id']}: observation visit {c.val(o, 'visit_id')!r} "
                f"differs from patch {pid!r} visit "
                f"{c.val(patch, 'visit_id')!r}", [o["id"], patch["id"]]))
    if patches and obs and not any(c.val(o, "patch_id") for o in obs):
        out.append(checks.review(
            "methodology", "POL-PATCH-LINK", "site", "medium",
            "FIT patches are recorded but no observation links to one; "
            "patch-level counts cannot be reconciled",
            [o["id"] for o in obs[:5]]))
    for p_ in patches.values():
        if not (c.val(p_, "target_plant_scientific_name")
                or c.val(p_, "target_plant_common_name")):
            out.append(checks.review(
                "methodology", "POL-PATCH-DATA", f"{p_['id']}:target",
                "medium",
                f"{p_['id']}: target plant not recorded; FIT counts are "
                "plant-specific", [p_["id"]]))
        area = checks.number(p_.get("patch_area_cm2"))
        if c.val(p_, "patch_area_cm2") and (area is None or area < 0):
            out.append(checks.finding(
                "methodology", "POL-PATCH-VALUES",
                f"{p_['id']}:patch_area_cm2", "medium",
                f"{p_['id']}: patch_area_cm2 "
                f"{c.val(p_, 'patch_area_cm2')!r} is not a non-negative "
                "number", [p_["id"]]))
        floral = checks.number(p_.get("floral_unit_count"))
        if c.val(p_, "floral_unit_count") and (floral is None
                                               or floral < 0
                                               or floral != int(floral)):
            out.append(checks.finding(
                "methodology", "POL-PATCH-VALUES",
                f"{p_['id']}:floral_unit_count", "medium",
                f"{p_['id']}: floral_unit_count "
                f"{c.val(p_, 'floral_unit_count')!r} is not a "
                "non-negative whole number", [p_["id"]]))
        if not c.val(p_, "patch_position"):
            out.append(checks.review(
                "methodology", "POL-PATCH-DATA", f"{p_['id']}:position",
                "medium",
                f"{p_['id']}: patch position on the flower not "
                "recorded; confirm where the 50x50 cm patch was placed",
                [p_["id"]]))
    return out


def _patch_links(run):
    """Observations naming a patch must reference a real patch row."""
    known = {c.val(p, "id") for p in records(run, "fit_patch")}
    return [checks.finding("integrity", "POL-LINK", o["id"], "high",
                           f"{o['id']}: patch_id {c.val(o, 'patch_id')!r} "
                           "does not match any FIT patch", [o["id"]])
            for o in records(run, "observation")
            if c.val(o, "patch_id") and c.val(o, "patch_id") not in known]


def _methodology(run):
    return _fit_window(run) + _fit_weather(run) + _fit_parameters(run) \
        + _fit_patches(run) + c.conditions_recorded(run, "POL-WEATHER")


CFG = {
    "prefix": "POL",
    "extra_checks": {"methodology": _methodology,
                     "integrity": _patch_links},
    "extra_links": (("fit_patch", "visit_id", "survey"),),
    "not_assessed": ("POL-PROTOCOL-NOT-ASSESSED: whether the recorded "
                     "patch position and floral-unit counts satisfy the "
                     "FIT Count method is professional judgement"),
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
        "REPORT-EFFORT": ("the count duration and weather recorded",
                          ("duration", "weather", "conditions")),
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
                     "method": ("method", "survey_method"),
                     "duration_min": ("duration_min", "count_duration_min",
                                      "duration", "duration_minutes"),
                     "patch_area": ("patch_area", "patch_size", "plot_size",
                                    "plot_area"),
                     "patch_id": ("patch_id", "fit_patch_id",
                                  "patch")})

FIT_PATCH = p.table(
    "fit_patch", "fit_patches.csv", {"id", "visit_id"}, {
        "id": ("patch_id", "id"),
        "visit_id": ("visit_id", "survey_id"),
        "target_plant_scientific_name": (
            "target_plant_scientific_name", "target_scientific_name",
            "plant_scientific_name"),
        "target_plant_common_name": ("target_plant_common_name",
                                     "target_common_name",
                                     "plant_common_name"),
        "patch_area_cm2": ("patch_area_cm2", "patch_area",
                           "patch_size_cm2"),
        "patch_position": ("patch_position", "position",
                           "patch_placement"),
        "floral_unit_definition": ("floral_unit_definition",
                                   "floral_units_definition"),
        "floral_unit_count": ("floral_unit_count", "floral_units",
                              "floral_unit_no"),
        "patch_photo_ref": ("patch_photo_ref", "patch_photo",
                            "photo_ref"),
        "observer": ("observer", "surveyor", "observer_id"),
        "notes": ("notes", "note")}, optional=True)

MODULE = SurveyModule(
    id="england.pollinator_survey",
    display_name="Pollinator FIT Count survey (UKPoMS)",
    survey_type="POLLINATOR_SURVEY",
    method="UKPoMS Flower-Insect Timed Count (FIT Count)",
    taxa=("Pollinators",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "pollinators.yaml",
    tables=(p.survey_table(), RECORD, FIT_PATCH),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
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
