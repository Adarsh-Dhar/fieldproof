"""England water vole survey: evidence-audit prototype (sourced checks, pending ecologist review)."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _is_nwvmp(run_method: str) -> bool:
    """True only when the recorded method is PTES NWVMP programme
    monitoring — the 15 Apr-15 Jun window is programme-specific and must
    not be applied to general development-survey water vole work."""
    m = (run_method or "").lower()
    return "nwvmp" in m or "monitoring programme" in m \
        or "monitoring program" in m


def _survey_window(run):
    """PTES NWVMP standard survey window: 15 April - 15 June.

    Programme-specific window; applies ONLY to visits whose recorded
    method selects NWVMP monitoring. Other water vole survey purposes are
    not window-restricted by this source (Natural England standing advice
    gives mid-April to September for planning surveys).
    """
    out = []
    for v in records(run, "survey"):
        if not _is_nwvmp(c.val(v, "method")):
            continue
        day = c.parse_date(v.get("survey_date"))
        if day is None:
            continue
        start = (day.month == 4 and day.day >= 15) or day.month == 5 \
            or (day.month == 6 and day.day <= 15)
        if not start:
            out.append(checks.review(
                "methodology", "WVO-SURVEY-WINDOW", v["id"], "medium",
                f"{v['id']}: visit outside the PTES NWVMP survey window "
                "(15 April - 15 June); confirm the survey purpose allows "
                "it", [v["id"]]))
    return out


def _planning_window(run):
    """NE/Defra protected-species standing advice, Table 2 survey
    timetable: water voles are surveyed mid-April to September in
    England. Applies to every visit regardless of method — the NWVMP
    programme window above is narrower and method-gated.
    """
    return c.season(run, "WVO-PLANNING-WINDOW", (4, 15), (9, 30),
                    "the published water vole survey window (mid-April "
                    "to September, NE standing advice Table 2)")


def _nwvmp_weather(run):
    """PTES NWVMP guidance: do not survey during flooding or heavy rain;
    wait for signs to re-accumulate afterwards. Recorded adverse
    conditions on an NWVMP visit are flagged for review."""
    out = []
    for v in records(run, "survey"):
        if not _is_nwvmp(c.val(v, "method")):
            continue
        if c.WET_RE.search(c.conditions_text(v)):
            out.append(checks.review(
                "methodology", "WVO-NWVMP-WEATHER", v["id"], "medium",
                f"{v['id']}: NWVMP visit recorded in rain or flooding; "
                "the programme guidance says not to survey then — "
                "confirm the timing was suitable", [v["id"]]))
    return out


def _nwvmp_effort(run):
    """PTES NWVMP: survey one bank of a 500 m transect, taking about
    45-60 minutes. Length and duration are optional evidence fields;
    recorded values outside the programme design are flagged, and NWVMP
    visits missing them are flagged so the gap is visible.
    """
    out = []
    for v in records(run, "survey"):
        if not _is_nwvmp(c.val(v, "method")):
            continue
        length = checks.number(v.get("transect_length_m"))
        if length is None:
            out.append(checks.review(
                "methodology", "WVO-NWVMP-EFFORT", v["id"], "medium",
                f"{v['id']}: transect length not recorded; NWVMP surveys "
                "one bank of a 500 m transect", [v["id"]]))
        elif length != 500:
            out.append(checks.review(
                "methodology", "WVO-NWVMP-EFFORT", v["id"], "medium",
                f"{v['id']}: transect length {length:g} m recorded; NWVMP "
                "surveys one bank of a 500 m transect", [v["id"]]))
        duration = checks.number(v.get("duration_min"))
        if duration is None:
            out.append(checks.review(
                "methodology", "WVO-NWVMP-EFFORT", v["id"], "medium",
                f"{v['id']}: survey duration not recorded; NWVMP "
                "guidance expects about 45-60 minutes", [v["id"]]))
        elif not (30 <= duration <= 90):
            out.append(checks.review(
                "methodology", "WVO-NWVMP-EFFORT", v["id"], "medium",
                f"{v['id']}: survey duration {duration:g} min recorded; "
                "NWVMP guidance expects about 45-60 minutes",
                [v["id"]]))
    return out


BANK_SIDES = {"left", "right", "unknown"}


def _bank_habitat(run):
    """Bank habitat suitability detail.

    The schema now records structured bank observations; links, controlled
    vocabularies, units and completeness are checked. Whether the bank is
    suitable habitat is professional judgement — FieldProof does not
    score it.
    """
    out = []
    for a in records(run, "bank_habitat_assessment"):
        side = c.val(a, "bank_side").lower()
        if side and side not in BANK_SIDES:
            out.append(checks.review(
                "methodology", "WVO-BANK-SIDE", a["id"], "medium",
                f"{a['id']}: bank_side {c.val(a, 'bank_side')!r} is not "
                "a controlled value (left/right/unknown)", [a["id"]]))
        elif not side:
            out.append(checks.review(
                "methodology", "WVO-BANK-SIDE", a["id"], "medium",
                f"{a['id']}: bank side not recorded", [a["id"]]))
        for field in ("bank_height_m", "bank_slope",
                      "vegetation_cover_percent"):
            raw = c.val(a, field)
            if not raw:
                continue
            n = checks.number(raw)
            if n is None or n < 0:
                out.append(checks.finding(
                    "methodology", "WVO-BANK-HABITAT",
                    f"{a['id']}:{field}", "medium",
                    f"{a['id']}: {field} {raw!r} is not a non-negative "
                    "number", [a["id"]]))
        cover = checks.number(a.get("vegetation_cover_percent"))
        if cover is not None and cover > 100:
            out.append(checks.finding(
                "methodology", "WVO-BANK-HABITAT",
                f"{a['id']}:vegetation_cover_percent", "medium",
                f"{a['id']}: vegetation_cover_percent {cover:g} "
                "exceeds 100%", [a["id"]]))
        observed = any(c.val(a, f) for f in (
            "bank_profile", "substrate_type", "vegetation_cover_percent",
            "burrowing_substrate_present", "water_level",
            "water_level_change", "erosion_or_flood_damage",
            "cover_notes"))
        if not observed:
            out.append(checks.review(
                "methodology", "WVO-BANK-HABITAT", f"{a['id']}:observations",
                "medium",
                f"{a['id']}: no bank habitat observations recorded",
                [a["id"]]))
        notes = " ".join(c.val(a, f) for f in
                         ("assessment_notes", "cover_notes")).lower()
        if any(w in notes for w in ("suitable", "unsuitable",
                                    "habitat quality")):
            if not c.val(a, "assessor"):
                out.append(checks.review(
                    "methodology", "WVO-BANK-SUITABILITY",
                    f"{a['id']}:assessor", "medium",
                    f"{a['id']}: a suitability conclusion is recorded "
                    "with no assessor", [a["id"]]))
            if not (c.val(a, "photo_ref") or observed):
                out.append(checks.review(
                    "methodology", "WVO-BANK-SUITABILITY",
                    f"{a['id']}:support", "medium",
                    f"{a['id']}: a suitability conclusion lacks "
                    "supporting observations or a photo reference",
                    [a["id"]]))
    return out


def _methodology(run):
    return _survey_window(run) + _planning_window(run) \
        + _nwvmp_weather(run) + _nwvmp_effort(run) + _bank_habitat(run) \
        + c.conditions_recorded(run, "WVO-CONDITIONS")


CFG = {
    "prefix": "WVO",
    "extra_checks": {"methodology": _methodology},
    "extra_links": (("bank_habitat_assessment", "reach_id", "reach"),
                    ("bank_habitat_assessment", "visit_id", "survey")),
    "not_assessed": ("WVO-PROTOCOL-NOT-ASSESSED: whether the recorded "
                     "bank habitat is suitable is professional "
                     "judgement; no suitability scoring model is "
                     "encoded"),
    "unit": {"kind": "reach", "label": "reach"},
    "record": {
        "kind": "observation", "filename": "vole_observations.csv",
        "unit_fk": "reach_id", "visit_fk": "visit_id",
        "date_field": "observed_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("species", "sign_type")},
    "taxon": {"mode": "known", "field": "species",
              "known": ("Arvicola amphibius",)},
    "report_docs": {
        "REPORT-EVIDENCE": ("the type of field sign recorded",
                            ("field sign", "latrine", "sign type")),
        "REPORT-EFFORT": ("survey effort or reach coverage",
                          ("effort", "reach", "coverage")),
    },
}

UNIT = p.table("reach", "reaches.csv", {"id"}, {
    "id": ("reach_id", "id", "watercourse_id"),
    "watercourse": ("watercourse", "watercourse_name", "river"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("observation", "vole_observations.csv",
                 {"id", "reach_id", "visit_id", "observed_at"}, {
                     "id": ("observation_id", "id"),
                     "reach_id": ("reach_id", "watercourse_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "observed_at": ("observed_at", "date", "datetime",
                                     "recorded_at"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "sign_type": ("sign_type", "sign", "signs_recorded",
                                   "evidence_type"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name"),
                     "lat": ("lat", "latitude"),
                     "lon": ("lon", "longitude", "lng")})

BANK_ASSESSMENT = p.table(
    "bank_habitat_assessment", "bank_habitat_assessments.csv",
    {"id", "reach_id", "visit_id"}, {
        "id": ("assessment_id", "id"),
        "reach_id": ("reach_id", "watercourse_id"),
        "visit_id": ("visit_id", "survey_id"),
        "bank_side": ("bank_side", "side"),
        "bank_profile": ("bank_profile", "profile"),
        "bank_height_m": ("bank_height_m", "bank_height"),
        "bank_slope": ("bank_slope", "slope"),
        "substrate_type": ("substrate_type", "substrate"),
        "vegetation_cover_percent": ("vegetation_cover_percent",
                                     "vegetation_cover", "cover_percent"),
        "vegetation_species": ("vegetation_species", "vegetation"),
        "burrowing_substrate_present": (
            "burrowing_substrate_present", "burrowing_substrate"),
        "water_level": ("water_level", "water_level_m"),
        "water_level_change": ("water_level_change", "level_change"),
        "erosion_or_flood_damage": ("erosion_or_flood_damage",
                                    "erosion", "flood_damage"),
        "cover_notes": ("cover_notes", "notes_cover"),
        "photo_ref": ("photo_ref", "photo", "image_ref"),
        "assessor": ("assessor", "observer_id", "surveyor"),
        "assessment_notes": ("assessment_notes", "notes")},
    optional=True)

def _survey_table():
    """Standard visit table plus the NWVMP transect length and duration
    fields used by the programme-effort checks."""
    return p.table("survey", "survey_visits.csv", {"id", "survey_date"}, {
        "id": ("visit_id", "id", "survey_id"),
        "survey_date": ("visit_date", "survey_date"),
        "surveyor": ("surveyor", "surveyor_id", "observer_id"),
        "method": ("method", "survey_method"),
        "conditions": ("conditions", "weather_notes", "conditions_desc"),
        "transect_length_m": ("transect_length_m", "transect_length",
                              "length_m", "transect_m"),
        "duration_min": ("duration_min", "survey_duration_min",
                         "duration", "duration_minutes")})


MODULE = SurveyModule(
    id="england.water_vole_survey",
    display_name="Water vole survey",
    survey_type="WATER_VOLE",
    method="Water vole survey (field signs and observation)",
    taxa=("Arvicola amphibius",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "water_voles.yaml",
    tables=(UNIT, _survey_table(), RECORD, BANK_ASSESSMENT),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"water voles?|arvicola",
    geo_layers=("boundary", "reaches", "habitats"),
    agent_context=(
        "Evidence is reaches, visits and observation records of water "
        "voles or their field signs (latrines, burrows, grazing). A sign "
        "shows use of that reach on that occasion only; an unsigned reach "
        "is a non-detection, not proof water voles are absent."),
    guidance_sources=(
        {"title": "Natural England: water voles (standing advice)",
         "url": "https://www.gov.uk/guidance/water-voles-advice-for-making-planning-decisions",
         "encoded": False},
        {"title": "PTES National Water Vole Monitoring Programme "
                   "(programme-specific method only)",
         "url": "https://ptes.org/get-involved/surveys/countryside/national-water-vole-monitoring-programme/",
         "encoded": True},),
    generic_query_terms=frozenset({"water vole", "water voles",
                                    "voles"}),
)
