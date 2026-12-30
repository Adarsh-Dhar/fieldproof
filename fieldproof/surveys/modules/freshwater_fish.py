"""England freshwater fish survey: evidence-traceability prototype.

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
            out.append(checks.finding(
                "methodology", "FISH-WATER-TEMP", r["id"], "high",
                f"{r['id']}: water temperature {temp:g}C exceeds the "
                f"interim {limit}C ceiling for "
                f"{'salmonids' if limit == 18 else 'coarse fish'} "
                "(EA preferred range 10-15C salmonids / 10-20C coarse; "
                "threshold pending ecologist confirmation)",
                [r["id"]]))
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


CFG = {
    "prefix": "FISH",
    "extra_checks": {"methodology": lambda run: _water_temperature(run)
                     + _survey_effort(run)},
    "not_assessed": ("FISH-PROTOCOL-NOT-ASSESSED: electrofishing "
                     "equipment configuration detail is not recorded in "
                     "the evidence schema"),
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

MODULE = SurveyModule(
    id="england.freshwater_fish_survey",
    display_name="Freshwater fish survey",
    survey_type="FRESHWATER_FISH",
    method="Freshwater fish survey (electrofishing)",
    taxa=("Freshwater fish",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "freshwater_fish.yaml",
    tables=(UNIT, p.survey_table(), RECORD),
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
