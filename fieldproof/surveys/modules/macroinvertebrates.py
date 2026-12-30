"""England freshwater macroinvertebrate survey.

Scope: river sampling methods covered by EA LIT 11610 (e.g. kick
sampling for RIVPACS). Pond/lake and other collection methods are out of
scope until separately specified.

Bespoke module (not built on surveys.prototype): samples and the taxa
identified from them form a two-level chain — reach -> visit -> sample ->
identification — so its checks are written directly against common.py.
"""
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from .. import taxonomy
from ..base import SurveyModule
from .. import prototype as p


def coverage(run):
    out = c.empty_tables(run, "coverage", "MAC-EVIDENCE-PRESENT",
                         ("reach", "survey", "sample", "identification"))
    out += c.locations(run, "reach", "MAC-LOCATION", allow_grid_ref=True)
    sampled = {c.val(s, "reach_id") for s in records(run, "sample")}
    out += [checks.review("coverage", "MAC-REACH-SAMPLED", r["id"], "medium",
                          f"{r['id']}: reach has no sample and no recorded "
                          "exclusion reason", [r["id"]])
            for r in records(run, "reach")
            if c.src(r) not in sampled and not c.val(r, "exclusion_reason")]
    return out


def timing(run):
    out = c.visit_dates(run, "MAC-CHRONOLOGY")
    out += c.matches_visit_date(run, "MAC-CHRONOLOGY", "sample",
                                "sampled_at", "visit_id")
    samples = {c.src(s): s for s in records(run, "sample")}
    for r in records(run, "identification"):
        s = samples.get(c.val(r, "sample_id"))
        if s is None:
            continue
        taken = c.parse_date(s.get("sampled_at"))
        analysed = c.parse_date(r.get("analysed_at"))
        if taken is None or analysed is None:
            out.append(checks.unknown("timing", "MAC-CHRONOLOGY", r["id"],
                       f"{r['id']}: sample or analysis date unreadable",
                       [r["id"], s["id"]]))
        elif analysed < taken:
            out.append(checks.finding("timing", "MAC-CHRONOLOGY", r["id"],
                       "high", f"{r['id']}: analysed before it was sampled",
                       [r["id"], s["id"]]))
    return out


def methodology(run):
    out = c.required_values(run, "methodology", "MAC-VISIT-DOC", "survey",
                            ("surveyor", "method"))
    out += c.required_values(run, "methodology", "MAC-SAMPLE-DOC", "sample",
                             ("sampler", "method"), "high")
    out += c.required_values(run, "methodology", "MAC-LAB-DOC",
                             "identification", ("analyst", "reference"))
    out += c.report_documents(run, {
        "MAC-REPORT-LIMITATIONS": (
            "survey limitations", ("limitation", "constraint", "deviation")),
        "MAC-REPORT-TAXONOMY": (
            "the taxonomic resolution or identification source",
            ("taxonomic", "identification", "resolution")),
        "MAC-REPORT-EFFORT": (
            "sampling effort such as sample duration or replicates",
            ("effort", "duration", "replicate")),
        "MAC-REPORT-INDICES": (
            "the biological quality indices used (e.g. BMWP, ASPT or "
            "RIVPACS)",
            ("bmwp", "aspt", "rivpacs", "biotic index",
             "biological monitoring"))})
    out += _sampling_season(run)
    out += _spate(run)
    out += _sample_effort(run)
    out += c.conditions_recorded(run, "MAC-CONDITIONS")
    out += _method_scope(run)
    return out + c.protocol_not_assessed(
        "MAC-PROTOCOL-NOT-ASSESSED",
        "quantitative effort units and replicate design detail are not "
        "recorded in the evidence schema")


def _spate(run):
    """LIT 11610: avoid sampling during and soon after spates — samples
    are not comparable and there is a safety risk. Recorded adverse
    conditions on a visit are flagged for review.
    """
    out = []
    for v in records(run, "survey"):
        if c.WET_RE.search(c.conditions_text(v)):
            out.append(checks.review(
                "methodology", "MAC-SPATE", v["id"], "medium",
                f"{v['id']}: conditions report rain or flooding; LIT "
                "11610 says avoid sampling during and after spates",
                [v["id"]]))
    return out


def _sample_effort(run):
    """LIT 11610 samples follow a standardised effort regime (e.g. a
    timed active sample); effort is an optional evidence field — its
    absence is flagged so an ecologist can confirm the regime used.
    """
    return [checks.review(
                "methodology", "MAC-EFFORT", s["id"], "medium",
                f"{s['id']}: sampling effort not recorded; LIT 11610 "
                "sampling is standardised by effort (e.g. sample "
                "duration)", [s["id"]])
            for s in records(run, "sample") if not c.val(s, "effort")]


def _sampling_season(run):
    """LIT 11610: RIVPACS reference covers spring/summer/autumn; winter
    is not adequately represented and winter samples are not recommended.
    """
    out = []
    for v in records(run, "survey"):
        day = c.parse_date(v.get("survey_date"))
        if day is not None and day.month in (12, 1, 2):
            out.append(checks.review(
                "methodology", "MAC-SEASON", v["id"], "medium",
                f"{v['id']}: winter visit; RIVPACS reference data do not "
                "adequately represent winter sampling — confirm the "
                "survey purpose allows it", [v["id"]]))
    return out


def _method_scope(run):
    """LIT 11610 covers standard river sampling methods (kick sample,
    Surber, boat and hand-net sampling); an unrecognised method cannot be
    audited against the encoded rules, so it is flagged for review.
    """
    known = ("kick", "surber", "boat", "net", "sample", "sweep", "stone")
    out = []
    for s in records(run, "sample"):
        method = c.val(s, "method").lower()
        if method and not any(k in method for k in known):
            out.append(checks.review(
                "methodology", "MAC-METHOD-SCOPE", s["id"], "medium",
                f"{s['id']}: sampling method {c.val(s, 'method')!r} is not "
                "a recognised LIT 11610 method; confirm it is within the "
                "scope of this rulebook", [s["id"]]))
    return out


def integrity(run):
    out = c.unique_ids(run, "MAC-ID",
                       ("reach", "survey", "sample", "identification"))
    out += c.links(run, "MAC-LINK", "sample", "visit_id", "survey")
    out += c.links(run, "MAC-LINK", "sample", "reach_id", "reach")
    out += c.links(run, "MAC-LINK", "identification", "sample_id", "sample")
    visits = {c.src(v): v for v in records(run, "survey")}
    for s in records(run, "sample"):
        v = visits.get(c.val(s, "visit_id"))
        if v is not None and c.val(v, "reach_id") \
                and c.val(v, "reach_id") != c.val(s, "reach_id"):
            out.append(checks.finding(
                "integrity", "MAC-LINK", s["id"], "high",
                f"{s['id']}: sample and visit name different reaches",
                [s["id"], v["id"]]))
    taxon_hits = []
    for r in records(run, "identification"):
        taxon = c.val(r, "taxon") or c.val(r, "species")
        if not taxon:
            continue
        taxon_hits.append(r["id"])
        if taxonomy.resolve(taxon)["status"] == "malformed":
            out.append(checks.review("integrity", "MAC-TAXON", r["id"], "low",
                       f"{r['id']}: taxon is not a scientific binomial; "
                       "ecologist to verify", [r["id"]]))
    if taxon_hits:
        out.append(checks.review("integrity", "MAC-PRESENCE-RECORDED",
                   "site", "critical", f"{len(taxon_hits)} taxon record(s) "
                   "exist; non-detection wording must be checked",
                   taxon_hits))
    return out


REACH = p.table("reach", "reaches.csv", {"id"}, {
    "id": ("reach_id", "id"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "longitude", "lng"),
    "grid_reference": ("grid_reference", "grid_ref"),
    "exclusion_reason": ("exclusion_reason", "excluded_reason")})

SURVEY = p.table("survey", "survey_visits.csv", {"id", "survey_date",
                                                 "reach_id"}, {
    "id": ("visit_id", "id", "survey_id"),
    "reach_id": ("reach_id", "site_id"),
    "survey_date": ("visit_date", "survey_date"),
    "surveyor": ("surveyor", "surveyor_id", "observer_id"),
    "method": ("method", "survey_method")})

SAMPLE = p.table("sample", "samples.csv",
                 {"id", "reach_id", "visit_id", "sampled_at"}, {
                     "id": ("sample_id", "id"),
                     "reach_id": ("reach_id", "site_id"),
                     "visit_id": ("visit_id", "survey_id"),
                     "sampled_at": ("sampled_at", "date", "datetime",
                                    "sample_date"),
                     "sampler": ("sampler", "surveyor", "observer_id"),
                     "method": ("method", "sampling_method"),
                     "effort": ("effort", "duration_min", "effort_minutes",
                                "effort_description", "sample_effort")})

IDENT = p.table("identification", "identifications.csv",
                {"id", "sample_id", "taxon", "analysed_at"}, {
                    "id": ("record_id", "id"),
                    "sample_id": ("sample_id", "sample"),
                    "taxon": ("taxon", "species", "species_scientific_name",
                              "scientific_name"),
                    "count": ("count", "total", "individuals"),
                    "analysed_at": ("analysed_at", "analysis_date", "date"),
                    "analyst": ("analyst", "identifier", "determiner"),
                    "reference": ("reference", "laboratory", "report_reference")})

MODULE = SurveyModule(
    id="england.macroinvertebrate_survey",
    display_name="Freshwater macroinvertebrate survey",
    survey_type="MACROINVERTEBRATE",
    method="River macroinvertebrate sampling (EA LIT 11610 scope, e.g. kick sampling)",
    taxa=("Macroinvertebrata",),
    rulebook_path=Path(__file__).parents[1] / "rules"
    / "macroinvertebrates.yaml",
    tables=(REACH, SURVEY, SAMPLE, IDENT),
    check_functions={"coverage": coverage, "timing": timing,
                     "methodology": methodology, "integrity": integrity},
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
    taxon_pattern=r"macroinvertebrates?|invertebrates?|aquatic invertebrates?",
    geo_layers=("boundary", "reaches", "habitats"),
    agent_context=(
        "Evidence is reaches, visits, samples and the taxa identified "
        "from each sample. An identification belongs to its sample only; "
        "a taxon absent from the identifications was not recorded, which "
        "is not proof of absence. Taxonomic resolution varies by analyst."),
    guidance_sources=(
        {"title": "EA LIT 11610 Freshwater macro-invertebrate sampling "
                   "in rivers (RIVPACS guidance)",
         "url": "https://wiki.therrc.co.uk/images/c/cd/LIT%2B11610%2B-%2BFreshwater%2Bmacro-invertebrate%2Bsampling%2Bin%2Brivers%2B09-12-2017.pdf",
         "encoded": True},
        {"title": "Freshwater Biological Association",
         "url": "https://www.fba.org.uk/",
         "encoded": False},),
    generic_query_terms=frozenset({"macroinvertebrate",
                                    "macroinvertebrates",
                                    "invertebrate", "invertebrates"}),
)
