"""England otter survey: evidence-audit prototype (sourced checks, pending ecologist review)."""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p


def _weather_doc(run):
    """Otter sign surveys should record survey conditions.

    Source: Natural England 'Otters: advice for making planning decisions'
    (England standing advice). Otter survey timing and conditions are
    weather-dependent; the exact section is pending ecologist confirmation
    (see otters.yaml OTT-WEATHER-DOC). NatureScot's otter survey guidance
    applies to Scotland only and is deliberately not used for this
    England module.
    """
    if records(run, "weather") or any(
            c.val(v, "conditions") or c.val(v, "weather_notes")
            for v in records(run, "survey")):
        return []
    return [checks.review("methodology", "OTT-WEATHER-DOC", "report",
                          "medium",
                          "survey conditions are recorded; otter sign "
                          "surveys should document weather (English "
                          "Nature IN112: sign surveys should avoid heavy "
                          "rain and recent flooding)")]


def _sign_detail(run):
    """Sign ageing and holt inspection detail.

    The schema now records assessor judgements on sign age and detailed
    holt checks. Links, chronology and required evidence references are
    checked; the age/condition judgements themselves are surfaced to the
    reviewer, never inferred by FieldProof.
    """
    out = []
    signs = {c.src(s): s for s in records(run, "sign")}
    for a in records(run, "sign_assessment"):
        sign = signs.get(c.val(a, "sign_id"))
        assessed = c.parse_date(a.get("assessed_at"))
        observed = c.parse_date(sign.get("observed_at")) if sign else None
        if assessed and observed and assessed < observed:
            out.append(checks.finding(
                "timing", "OTT-ASSESSMENT-TIME", a["id"], "high",
                f"{a['id']}: assessment predates the sign observation "
                "unless retrospectively documented", [a["id"]]))
        if not c.val(a, "assessor"):
            out.append(checks.review(
                "methodology", "OTT-SIGN-AGE", f"{a['id']}:assessor",
                "medium",
                f"{a['id']}: sign age assessment has no assessor; the "
                "ageing judgement must be attributable", [a["id"]]))
        if not (c.val(a, "age_category") or c.val(a, "age_basis")):
            out.append(checks.review(
                "methodology", "OTT-SIGN-AGE", f"{a['id']}:age",
                "medium",
                f"{a['id']}: no age category or basis recorded; the "
                "assessor's ageing judgement is undocumented", [a["id"]]))
    for h in records(run, "holt_check"):
        if not any(c.val(h, f) for f in ("spraint_present",
                                         "footprints_present",
                                         "bedding_present",
                                         "other_signs")):
            out.append(checks.review(
                "methodology", "OTT-HOLT-EVIDENCE", f"{h['id']}:signs",
                "medium",
                f"{h['id']}: holt check records no signs at all; "
                "confirm the inspection outcome was recorded",
                [h["id"]]))
        if not c.val(h, "photo_ref") and not c.val(h, "inspection_method"):
            out.append(checks.review(
                "methodology", "OTT-HOLT-EVIDENCE",
                f"{h['id']}:provenance", "medium",
                f"{h['id']}: holt check has neither a photo reference "
                "nor an inspection method; supporting evidence is "
                "needed where a conclusion relies on it", [h["id"]]))
    return out


def _recent_weather(run):
    """IN112 (Monitoring the Otter): avoid surveying during and shortly
    after heavy rain or high water — spraints and other signs are washed
    away. Recorded conditions that report flood/rain are flagged.
    """
    out = []
    for v in records(run, "survey"):
        text = c.conditions_text(v)
        if c.WET_RE.search(text):
            out.append(checks.review(
                "methodology", "OTT-RECENT-WEATHER", v["id"], "medium",
                f"{v['id']}: conditions report rain or flooding; otter "
                "signs are easily washed away — confirm the survey "
                "timing was suitable (IN112)", [v["id"]]))
    return out


CFG = {
    "prefix": "OTT",
    "extra_checks": {"methodology": lambda run: _weather_doc(run)
                     + _recent_weather(run) + _sign_detail(run)},
    "extra_links": (("sign_assessment", "sign_id", "sign"),
                    ("holt_check", "reach_id", "reach"),
                    ("holt_check", "visit_id", "survey")),
    "not_assessed": ("OTT-PROTOCOL-NOT-ASSESSED: whether the recorded "
                     "sign age and holt condition support a survey "
                     "conclusion is professional judgement, not "
                     "automated"),
    "unit": {"kind": "reach", "label": "reach"},
    "record": {
        "kind": "sign", "filename": "field_signs.csv",
        "unit_fk": "reach_id", "visit_fk": "visit_id",
        "date_field": "observed_at", "doc_fields": ("observer",),
    },
    "presence": {"fields": ("sign_type", "species")},
    "taxon": {"mode": "known", "field": "species", "known": ("Lutra lutra",)},
    "report_docs": {
        "REPORT-EVIDENCE": ("the type of field sign recorded",
                            ("field sign", "spraint", "sign type")),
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

RECORD = p.table("sign", "field_signs.csv",
                 {"id", "reach_id", "visit_id", "observed_at"}, {
                     "id": ("sign_id", "id"),
                     "reach_id": ("reach_id", "watercourse_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "observed_at": ("observed_at", "date", "datetime",
                                     "recorded_at"),
                     "observer": ("observer", "surveyor", "observer_id"),
                     "sign_type": ("sign_type", "sign", "signs_recorded",
                                   "evidence_type"),
                     "species": ("species", "species_scientific_name",
                                 "scientific_name")})

SIGN_ASSESSMENT = p.table(
    "sign_assessment", "sign_assessments.csv",
    {"id", "sign_id"}, {
        "id": ("assessment_id", "id"),
        "sign_id": ("sign_id", "field_sign_id"),
        "assessed_at": ("assessed_at", "assessment_date", "date"),
        "assessor": ("assessor", "observer_id", "surveyor"),
        "age_category": ("age_category", "age_class"),
        "age_basis": ("age_basis", "basis"),
        "confidence": ("confidence", "confidence_level"),
        "photo_ref": ("photo_ref", "photo", "image_ref"),
        "notes": ("notes", "note")}, optional=True)

HOLT_CHECK = p.table(
    "holt_check", "holt_checks.csv", {"id", "reach_id", "visit_id"}, {
        "id": ("holt_check_id", "id"),
        "reach_id": ("reach_id", "watercourse_id"),
        "visit_id": ("visit_id", "survey_id"),
        "holt_id": ("holt_id", "holt"),
        "entrance_condition": ("entrance_condition", "condition"),
        "spraint_present": ("spraint_present", "spraints"),
        "footprints_present": ("footprints_present", "footprints"),
        "bedding_present": ("bedding_present", "bedding"),
        "other_signs": ("other_signs", "other_sign"),
        "inspection_method": ("inspection_method", "method"),
        "assessor": ("assessor", "observer_id", "surveyor"),
        "photo_ref": ("photo_ref", "photo", "image_ref"),
        "notes": ("notes", "note")}, optional=True)

MODULE = SurveyModule(
    id="england.otter_survey",
    display_name="Otter survey",
    survey_type="OTTER_SURVEY",
    method="Otter survey (field signs and observation)",
    taxa=("Lutra lutra",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "otters.yaml",
    tables=(UNIT, p.survey_table(), RECORD, SIGN_ASSESSMENT, HOLT_CHECK),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"otters?|lutra",
    geo_layers=("boundary", "reaches", "habitats"),
    agent_context=(
        "Evidence is reaches, visits and field-sign records (spraints, "
        "footprints, holts). A sign shows otter presence in that reach on "
        "that occasion only; an unsigned reach is a non-detection, not "
        "proof otters are absent."),
    guidance_sources=(
        {"title": "Natural England: otters (standing advice, England)",
         "url": "https://www.gov.uk/guidance/otters-advice-for-making-planning-decisions",
         "encoded": True},
        {"title": "PTES otter monitoring",
         "url": "https://ptes.org/",
         "encoded": False},),
    generic_query_terms=frozenset({"otter", "otters"}),
)
