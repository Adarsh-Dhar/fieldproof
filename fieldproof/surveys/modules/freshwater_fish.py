"""England freshwater fish survey: evidence-audit prototype (sourced checks, pending ecologist review).

Scope: electrofishing only. Netting, trapping and observation are
different methods with different effort, licence and interpretability
requirements; they are out of scope until separately specified modules
exist. The encoded temperature check cites Environment Agency electrofishing
guidance and applies only to records whose method is electric fishing.
"""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule
from .. import prototype as p

# Genera treated as salmonids for the EA electric-fishing temperature limit.
SALMONID_GENERA = {"salmo", "salvelinus", "coregonus", "thymallus"}


def _water_temperature(run):
    """EA electric-fishing guidance: avoid extremes of water temperature.

    EA best-practice guidance gives a PREFERRED range of 10-20C for coarse
    fish and 10-15C for salmonids; the coded 18C/20C ceilings are interim
    FieldProof thresholds pending ecologist confirmation against the exact
    SOP section (see freshwater_fish.yaml FISH-WATER-TEMP). Only evaluated
    for records whose method is electric fishing.
    """
    out = []
    for r in records(run, "record"):
        if "electric" not in c.val(r, "method").lower():
            continue
        temp = checks.number(r.get("water_temperature"))
        if temp is None:
            out.append(checks.review(
                "methodology", "FISH-WATER-TEMP", r["id"], "medium",
                f"{r['id']}: electric-fishing record has no water "
                "temperature; EA guidance prefers 10-15C (salmonids) / "
                "10-20C (coarse fish)", [r["id"]]))
            continue
        genus = c.val(r, "species").split(" ", 1)[0].lower()
        limit = 18 if genus in SALMONID_GENERA else 20
        if temp < 10:
            out.append(checks.review(
                "methodology", "FISH-WATER-TEMP", r["id"], "medium",
                f"{r['id']}: water temperature {temp:g}C is below the "
                "preferred 10C minimum (EA best practice); confirm the "
                "survey was effective", [r["id"]]))
        elif temp > limit:
            # The 18C/20C ceilings are interim FieldProof values pending
            # ecologist confirmation against the exact EA SOP section —
            # an unconfirmed provisional threshold is a review item, not
            # a deterministic failure.
            out.append(checks.review(
                "methodology", "FISH-WATER-TEMP", r["id"], "medium",
                f"{r['id']}: water temperature {temp:g}C exceeds the "
                f"interim {limit}C ceiling for "
                f"{'salmonids' if limit == 18 else 'coarse fish'} "
                "(provisional threshold pending ecologist confirmation "
                "against the cited EA guidance; EA preferred range "
                "10-15C salmonids / 10-20C coarse)", [r["id"]]))
    return out


def _survey_effort(run):
    """EA electrofishing practice: catch per unit effort is meaningless
    without recorded effort, and electric fishing normally requires
    authorisation. Both are optional evidence fields on each record;
    absence on an electric-fishing record is a review item.
    """
    out = []
    for r in records(run, "record"):
        if "electric" not in c.val(r, "method").lower():
            continue
        if not c.val(r, "effort"):
            out.append(checks.review(
                "methodology", "FISH-EFFORT", r["id"], "medium",
                f"{r['id']}: no survey effort recorded; catch rates "
                "cannot be compared without effort (EA best practice)",
                [r["id"]]))
        if not c.val(r, "authorisation"):
            out.append(checks.review(
                "methodology", "FISH-AUTHORISATION", r["id"], "medium",
                f"{r['id']}: no authorisation or licence reference "
                "recorded for electric fishing", [r["id"]]))
    return out


def _equipment(run):
    """Electrofishing equipment configuration.

    EA electrofishing SOP practice records the settings used; the schema
    now captures them per visit. Presence, numeric validity, calibration
    chronology and serial consistency are checked. Safe operating ranges
    are NOT invented — adequacy remains ecologist review.
    """
    out = []
    settings = records(run, "electrofishing_settings")
    visits = {c.src(v): v for v in records(run, "survey")}
    electric_visits = [v for v in visits.values()
                       if "electric" in c.val(v, "method").lower()]
    by_visit = {}
    for s in settings:
        by_visit.setdefault(c.val(s, "visit_id"), []).append(s)
    for v in electric_visits:
        if c.src(v) not in by_visit:
            out.append(checks.review(
                "methodology", "FISH-EQUIPMENT", v["id"], "medium",
                f"{v['id']}: electric-fishing visit has no equipment "
                "settings record; EA practice records the configuration "
                "used", [v["id"]]))
    numeric_fields = ("voltage_v", "current_a", "pulse_frequency_hz",
                      "pulse_width_ms", "duty_cycle_percent",
                      "conductivity_us_cm")
    serials = {}
    for s in settings:
        for field in numeric_fields:
            raw = c.val(s, field)
            if raw and checks.number(raw) is None:
                out.append(checks.finding(
                    "methodology", "FISH-EQUIPMENT-VALUES",
                    f"{s['id']}:{field}", "medium",
                    f"{s['id']}: {field} {raw!r} is not a number "
                    f"(unit: {field.rsplit('_', 1)[-1]})", [s["id"]]))
        duty = checks.number(s.get("duty_cycle_percent"))
        if duty is not None and not (0 < duty <= 100):
            out.append(checks.finding(
                "methodology", "FISH-EQUIPMENT-VALUES",
                f"{s['id']}:duty_cycle_percent", "medium",
                f"{s['id']}: duty_cycle_percent {duty:g} is outside "
                "0-100%", [s["id"]]))
        cal = c.parse_date(s.get("calibration_date"))
        v = visits.get(c.val(s, "visit_id"))
        day = c.parse_date(v.get("survey_date")) if v else None
        if cal and day and cal > day:
            out.append(checks.finding(
                "methodology", "FISH-EQUIPMENT-VALUES",
                f"{s['id']}:calibration_date", "high",
                f"{s['id']}: calibration_date is after the survey date",
                [s["id"]]))
        if not c.val(s, "settings_record_ref"):
            out.append(checks.review(
                "methodology", "FISH-EQUIPMENT", s["id"], "medium",
                f"{s['id']}: no settings record reference; the "
                "configuration document should be retained", [s["id"]]))
        model = c.val(s, "equipment_model")
        serial = c.val(s, "serial_number")
        if model and serial:
            serials.setdefault(model.lower(), {}) \
                .setdefault(serial, s["id"])
    for model, seen in serials.items():
        if len(seen) > 1:
            out.append(checks.review(
                "methodology", "FISH-EQUIPMENT", "site", "medium",
                f"Equipment model {model!r} appears with "
                f"{len(seen)} different serial numbers; confirm the "
                "records are consistent",
                list(seen.values())))
    return out


CFG = {
    "prefix": "FISH",
    "extra_checks": {"methodology": lambda run: _water_temperature(run)
                     + _survey_effort(run) + _equipment(run)},
    "extra_links": (("electrofishing_settings", "visit_id", "survey"),),
    "not_assessed": ("FISH-PROTOCOL-NOT-ASSESSED: whether the recorded "
                     "electrofishing settings were safe and effective "
                     "for the conditions is professional judgement; no "
                     "operating ranges are encoded"),
    "unit": {"kind": "waterbody", "label": "waterbody"},
    "record": {
        "kind": "record", "filename": "fish_records.csv",
        "unit_fk": "waterbody_id", "visit_fk": "visit_id",
        "date_field": "sampled_at",
        "count_field": "count",
        "doc_fields": ("observer", "method"),
    },
    "presence": {"fields": ("species",)},
    "taxon": {"mode": "binomial", "field": "species"},
    "report_docs": {
        "REPORT-EFFORT": ("survey effort such as effort or duration",
                          ("effort", "duration", "person hours")),
        "REPORT-LICENCE": ("licence or authorisation for electric "
                           "fishing",
                           ("licence", "authorisation", "permit")),
    },
}

UNIT = p.table("waterbody", "waterbodies.csv", {"id"}, {
    "id": ("waterbody_id", "id", "site_id"),
    "waterbody_type": ("waterbody_type", "type", "watercourse"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

RECORD = p.table("record", "fish_records.csv",
                 {"id", "waterbody_id", "visit_id", "sampled_at",
                  "species"}, {
                      "id": ("record_id", "id"),
                      "waterbody_id": ("waterbody_id", "site_id"),
                      "visit_id": ("visit_id", "survey_id"),
                      "sampled_at": ("sampled_at", "date", "datetime",
                                     "sample_date"),
                      "observer": ("observer", "surveyor", "observer_id"),
                      "method": ("method", "survey_method"),
                      "species": ("species", "species_scientific_name",
                                  "scientific_name", "taxon"),
                      "count": ("count", "total", "individuals"),
                      "life_stage": ("life_stage", "size_class"),
                      "water_temperature": ("water_temperature",
                                            "water_temp", "temperature"),
                      "effort": ("effort", "effort_duration_min",
                                 "duration_min", "effort_description"),
                      "authorisation": ("authorisation", "licence_ref",
                                        "permit", "authority")})

SETTINGS = p.table(
    "electrofishing_settings", "electrofishing_settings.csv",
    {"id", "visit_id"}, {
        "id": ("settings_id", "id"),
        "visit_id": ("visit_id", "survey_id"),
        "equipment_make": ("equipment_make", "make"),
        "equipment_model": ("equipment_model", "model"),
        "serial_number": ("serial_number", "serial"),
        "waveform": ("waveform", "wave_form"),
        "voltage_v": ("voltage_v", "voltage"),
        "current_a": ("current_a", "current"),
        "pulse_frequency_hz": ("pulse_frequency_hz",
                               "pulse_frequency", "frequency_hz"),
        "pulse_width_ms": ("pulse_width_ms", "pulse_width"),
        "duty_cycle_percent": ("duty_cycle_percent", "duty_cycle"),
        "electrode_configuration": ("electrode_configuration",
                                    "electrode_config"),
        "anode_type": ("anode_type", "anode"),
        "cathode_type": ("cathode_type", "cathode"),
        "conductivity_us_cm": ("conductivity_us_cm", "conductivity"),
        "calibration_date": ("calibration_date", "calibrated_at"),
        "settings_record_ref": ("settings_record_ref",
                                "settings_ref", "config_ref"),
        "operator": ("operator", "surveyor", "observer_id")},
    optional=True)

MODULE = SurveyModule(
    id="england.freshwater_fish_survey",
    display_name="Freshwater fish survey",
    survey_type="FRESHWATER_FISH",
    method="Freshwater fish survey (electrofishing)",
    taxa=("Freshwater fish",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "freshwater_fish.yaml",
    tables=(UNIT, p.survey_table(), RECORD, SETTINGS),
    check_functions=p.checks_for(CFG),
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"fish|freshwater fish",
    geo_layers=("boundary", "waterbodies", "habitats"),
    agent_context=(
        "Evidence is waterbodies, visits and fish records per species. A "
        "record shows that species in that waterbody on that occasion "
        "only; a species not recorded was not detected, which is not "
        "proof of absence. Catchability differs between methods."),
    guidance_sources=(
        {"title": "Environment Agency: Electric fishing operations "
                   "(equipment and working practices), OI 993_08",
         "url": "https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/806271/EA_electrofishing_SOP.pdf",
         "encoded": True},
        {"title": "Environment Agency: Development of best practice for "
                   "Agency electric fishing operations (SW2-054)",
         "url": "https://assets.publishing.service.gov.uk/media/5a7ca6c6e5274a2f304ef392/sw2-054-ts-e-e.pdf",
         "encoded": True},),
    generic_query_terms=frozenset({"fish", "freshwater fish"}),
)
