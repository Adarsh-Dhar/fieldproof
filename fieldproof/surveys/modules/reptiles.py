"""England reptile presence/absence: evidence-traceability prototype."""
from datetime import timedelta
from pathlib import Path

from ... import checks, store
from ...ingest import records
from .. import common as c
from .. import taxonomy
from ..base import SurveyModule, TableSpec

# Plausibility only: a name match never proves a field identification.
NATIVE = {"zootoca vivipara", "anguis fragilis", "natrix helvetica",
          "vipera berus", "lacerta agilis", "coronella austriaca"}


def coverage(run):
    checked = {c.val(r, "refuge_id") for r in records(run, "refuge_check")}
    out = c.empty_tables(run, "coverage", "REP-EVIDENCE-PRESENT", ("refuge",))
    out += c.locations(run, "refuge", "REP-REFUGE-LOCATION", allow_grid_ref=True)
    out += [checks.review("coverage", "REP-REFUGE-CHECKED", r["id"], "medium",
                          f"{r['id']}: refuge has no recorded check", [r["id"]])
            for r in records(run, "refuge") if c.src(r) not in checked]
    if "habitats" not in (store.get(run, "meta", "geo") or {}):
        out.append(checks.nodoc("coverage", "REP-HABITAT-MAP", "site", "medium",
                                "habitats.geojson is missing"))
    return out


def timing(run):
    out = c.visit_dates(run, "REP-CHRONOLOGY")
    out += c.matches_visit_date(run, "REP-CHRONOLOGY", "refuge_check",
                                "checked_at", "visit_id")
    refuges = {c.src(r): r for r in records(run, "refuge")}
    for chk in records(run, "refuge_check"):
        refuge = refuges.get(c.val(chk, "refuge_id"))
        if refuge is None:
            continue
        laid = c.parse_date(refuge.get("deployed_at"))
        seen = c.parse_date(chk.get("checked_at"))
        if laid and seen and seen < laid:
            out.append(checks.finding("timing", "REP-CHECK-BEFORE-DEPLOY",
                       chk["id"], "high",
                       f"{chk['id']}: checked before the refuge was deployed",
                       [chk["id"], refuge["id"]]))
        elif laid and seen and seen < laid + timedelta(days=14):
            # Artificial refuges should be left undisturbed for about two
            # weeks before checking so reptiles can find them (Froglife
            # Reptile Survey Booklet, Nov 2021; ARC/ Natural England-based
            # survey methodologies).
            out.append(checks.finding(
                "timing", "REP-REFUGE-BEDDING", chk["id"], "high",
                f"{chk['id']}: refuge checked less than 14 days after "
                "deployment; guidance expects refuges left undisturbed "
                "for about two weeks first", [chk["id"], refuge["id"]]))
    return out


def methodology(run):
    out = c.required_values(run, "methodology", "REP-DEPLOYMENT-DOC", "refuge",
                            ("refuge_type", "deployed_at"))
    out += c.required_values(run, "methodology", "REP-VISIT-DOC", "survey",
                             ("surveyor", "method"))
    if not records(run, "weather") and not any(
            c.val(v, "conditions") or c.val(v, "weather_notes")
            for v in records(run, "survey")):
        out.append(checks.review("methodology", "REP-WEATHER-DOC", "report",
                                 "medium", "No survey conditions are recorded"))
    out += c.report_documents(run, {
        "REP-REPORT-LIMITATIONS": ("survey limitations",
                                   ("limitation", "constraint", "deviation")),
        "REP-REPORT-COMPETENCE": ("surveyor competence or licence",
                                  ("competence", "licence", "experience"))})
    return out + c.protocol_not_assessed("REP-PROTOCOL-NOT-ASSESSED")


def integrity(run):
    out = c.unique_ids(run, "REP-ID", ("refuge", "survey", "refuge_check",
                                       "observation"))
    out += c.links(run, "REP-LINK", "refuge_check", "refuge_id", "refuge")
    out += c.links(run, "REP-LINK", "refuge_check", "visit_id", "survey")
    out += c.links(run, "REP-LINK", "observation", "survey_id", "survey")
    sightings = []
    for kind in ("observation", "refuge_check"):
        for r in records(run, kind):
            name = c.val(r, "species").lower()
            if not name:
                continue
            sightings.append(r["id"])
            if taxonomy.resolve(name, NATIVE)["status"] in (
                    "malformed", "unresolved"):
                out.append(checks.review("integrity", "REP-TAXON", r["id"], "low",
                           f"{r['id']}: taxon is unrecognised; ecologist to "
                           "verify", [r["id"]]))
    if sightings:
        out.append(checks.review("integrity", "REP-PRESENCE-RECORDED", "site",
                   "critical", f"{len(sightings)} reptile record(s) exist; "
                   "non-detection wording must be checked", sightings))
    return out


def _spec(kind, filename, required, extra=None, optional=False):
    aliases = {k: (k,) for k in required}
    aliases.update(extra or {})
    return TableSpec(kind, filename, frozenset(required), aliases, optional)


SPECIES = {"species": ("species", "species_scientific_name", "scientific_name")}

MODULE = SurveyModule(
    id="england.reptile_presence_absence",
    display_name="Reptile presence/absence",
    survey_type="REPTILE_PA",
    method="Artificial refuge and visual search",
    taxa=tuple(sorted(n.capitalize() for n in NATIVE)),
    rulebook_path=Path(__file__).parents[1] / "rules" / "reptiles.yaml",
    tables=(
        _spec("refuge", "refuges.csv", {"id"},
              {"id": ("refuge_id", "id"), "lat": ("lat", "latitude"),
               "lon": ("lon", "longitude", "lng"),
               "grid_reference": ("grid_reference", "grid_ref")}),
        _spec("survey", "survey_visits.csv", {"id", "survey_date"},
              {"id": ("visit_id", "id"),
               "survey_date": ("visit_date", "survey_date"),
               "surveyor": ("surveyor", "surveyor_id")}),
        _spec("refuge_check", "refuge_checks.csv",
              {"id", "refuge_id", "visit_id", "checked_at"},
              {"id": ("check_id", "id"), **SPECIES}),
        _spec("observation", "observations.csv",
              {"id", "survey_id", "species"},
              {"id": ("observation_id", "id"),
               "survey_id": ("visit_id", "survey_id"), **SPECIES,
               "lat": ("lat", "latitude"),
               "lon": ("lon", "longitude", "lng")}, optional=True),
    ),
    check_functions={"coverage": coverage, "timing": timing,
                     "methodology": methodology, "integrity": integrity},
    validation_status="ecologist_review_pending",
    taxon_pattern=r"reptiles?|lizards?|snakes?|slow[- ]?worms?|adders?",
    geo_layers=("boundary", "habitats"),
    agent_context=(
        "Evidence is refuges, visits, refuge checks and visual observations. "
        "There is no universal visit count. A check with no animal is a "
        "non-detection on that occasion only."),
    guidance_sources=(
        {"title": "Natural England: reptiles",
         "url": "https://www.gov.uk/guidance/reptiles-advice-for-making-planning-decisions",
         "encoded": False},
        {"title": "Froglife: Reptile Survey Booklet (Nov 2021)",
         "url": "https://www.froglife.org/wp-content/uploads/2022/03/Reptile-Survey-Booklet-Nov-2021-Update.pdf",
         "encoded": True}),
    generic_query_terms=frozenset({"reptile", "reptiles"}),
)
