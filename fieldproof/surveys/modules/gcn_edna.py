"""England great crested newt pond eDNA: evidence-traceability prototype."""
from datetime import date
from pathlib import Path

from ... import checks
from ...ingest import records
from .. import common as c
from ..base import SurveyModule, TableSpec

POSITIVE = {"positive", "detected"}
NEGATIVE = {"negative", "not detected"}
COORDS = {"lat": ("lat", "latitude"), "lon": ("lon", "longitude", "lng")}
CHAIN = (("result", "sample_id", "sample"), ("sample", "pond_id", "pond"),
         ("sample", "visit_id", "survey"), ("survey", "pond_id", "pond"))


def coverage(run):
    sampled = {c.val(s, "pond_id") for s in records(run, "sample")}
    out = c.empty_tables(run, "coverage", "GCN-EVIDENCE-PRESENT", ("pond",))
    out += c.locations(run, "pond", "GCN-POND-LOCATION", allow_grid_ref=True)
    out += [checks.review("coverage", "GCN-POND-SAMPLED", p["id"], "medium",
                          f"{p['id']}: pond has no eDNA sample and no recorded "
                          "exclusion reason", [p["id"]])
            for p in records(run, "pond")
            if c.src(p) not in sampled and not c.val(p, "exclusion_reason")]
    return out


def timing(run):
    out = c.visit_dates(run, "GCN-CHRONOLOGY")
    out += c.matches_visit_date(run, "GCN-CHRONOLOGY", "sample", "sample_date",
                                "visit_id")
    samples = {c.src(s): s for s in records(run, "sample")}
    for r in records(run, "lab_result"):
        s = samples.get(c.val(r, "sample_id"))
        if s is None:
            continue
        taken = c.parse_date(s.get("sample_date"))
        analysed = c.parse_date(r.get("analysis_date"))
        if taken is None or analysed is None:
            out.append(checks.unknown("timing", "GCN-CHRONOLOGY", r["id"],
                       f"{r['id']}: sample or analysis date unreadable",
                       [r["id"], s["id"]]))
        elif analysed < taken:
            out.append(checks.finding("timing", "GCN-CHRONOLOGY", r["id"],
                       "high", f"{r['id']}: analysed before it was sampled",
                       [r["id"], s["id"]]))
    return out


def methodology(run):
    out = c.required_values(run, "methodology", "GCN-PROTOCOL-DOC", "survey",
                            ("surveyor", "protocol_version"))
    out += c.required_values(run, "methodology", "GCN-CUSTODY", "sample",
                             ("sampler", "chain_of_custody_reference"), "high")
    out += c.required_values(run, "methodology", "GCN-LAB-DOC", "lab_result",
                             ("laboratory", "report_reference"))
    for r in records(run, "lab_result"):
        if not any("control" in str(k).lower() and c.val(r, k) for k in r):
            out.append(checks.review("methodology", "GCN-LAB-CONTROLS", r["id"],
                       "medium", f"{r['id']}: no laboratory control result is "
                       "recorded; ecologist to confirm what the protocol "
                       "requires", [r["id"]]))
    out += c.report_documents(run, {
        "GCN-REPORT-LIMITATIONS": (
            "survey limitations", ("limitation", "constraint", "deviation")),
        "GCN-LAB-QA": (
            "the laboratory's quality assurance or accreditation",
            ("accreditation", "quality assurance", "iso 17025", "ukas"))})
    out += _sampling_window(run)
    return out + c.protocol_not_assessed("GCN-PROTOCOL-NOT-ASSESSED")


def _in_edna_window(day: date) -> bool:
    """Published eDNA sampling window: 15 April - 30 June.

    Source: Natural England Technical Advice Note WC1067 / NECR476 evidence
    review for GCN eDNA monitoring protocols.
    """
    return (day.month == 4 and day.day >= 15) or day.month == 5 \
        or (day.month == 6 and day.day <= 30)


def _sampling_window(run):
    out = []
    for s in records(run, "sample"):
        day = c.parse_date(s.get("sample_date"))
        if day is not None and not _in_edna_window(day):
            out.append(checks.review(
                "methodology", "GCN-SAMPLING-WINDOW", s["id"], "medium",
                f"{s['id']}: sampled outside the published eDNA window "
                "(15 April - 30 June, NE WC1067); ecologist to confirm "
                "whether the survey purpose allows it", [s["id"]]))
    return out


def integrity(run):
    out = c.unique_ids(run, "GCN-ID", ("pond", "survey", "sample", "lab_result"))
    for child, fk, parent in CHAIN:
        kind = "lab_result" if child == "result" else child
        out += c.links(run, "GCN-LINK", kind, fk, parent)
    visits = {c.src(v): v for v in records(run, "survey")}
    for s in records(run, "sample"):
        v = visits.get(c.val(s, "visit_id"))
        if v and c.val(v, "pond_id") != c.val(s, "pond_id"):
            out.append(checks.finding("integrity", "GCN-LINK", f"{s['id']}/pond",
                       "high", f"{s['id']}: sample and visit name different ponds",
                       [s["id"], v["id"]]))
    by_sample = {}
    for r in records(run, "lab_result"):
        by_sample.setdefault(c.val(r, "sample_id"), []).append(r)
    waiting = [s["id"] for s in records(run, "sample")
               if c.src(s) not in by_sample]
    if waiting or not by_sample:
        out.append(checks.unknown("integrity", "GCN-RESULT-COMPLETE", "site",
                   f"{len(waiting)} sample(s) have no laboratory result. A "
                   "missing result is not a negative result", waiting))
    positives = []
    for sample_id, results in by_sample.items():
        values = {c.val(r, "result").lower() for r in results}
        ids = [r["id"] for r in results]
        positives += [r["id"] for r in results
                      if c.val(r, "result").lower() in POSITIVE]
        if values & POSITIVE and values & NEGATIVE:
            out.append(checks.finding("integrity", "GCN-RESULT-CONFLICT",
                       sample_id, "critical",
                       f"Sample {sample_id} has conflicting results", ids))
        if values - POSITIVE - NEGATIVE:
            out.append(checks.review("integrity", "GCN-RESULT-UNREADABLE",
                       sample_id, "high",
                       f"Sample {sample_id} has a result that is neither "
                       "positive nor negative; ecologist to interpret", ids))
    if positives:
        out.append(checks.review("integrity", "GCN-POSITIVE-RESULT", "site",
                   "critical", f"{len(positives)} positive eDNA result(s) on "
                   "record; non-detection wording must be checked", positives))
    return out


def _spec(kind, filename, required, extra=None):
    aliases = {k: (k,) for k in required}
    aliases.update(extra or {})
    return TableSpec(kind, filename, frozenset(required), aliases)


MODULE = SurveyModule(
    id="england.gcn_edna",
    display_name="Great Crested Newt pond eDNA",
    survey_type="GCN_EDNA",
    method="Pond environmental DNA sampling",
    taxa=("Triturus cristatus",),
    rulebook_path=Path(__file__).parents[1] / "rules" / "gcn_edna.yaml",
    tables=(
        _spec("pond", "ponds.csv", {"id"}, {"id": ("pond_id", "id"), **COORDS}),
        _spec("survey", "survey_visits.csv", {"id", "pond_id", "survey_date"},
              {"id": ("visit_id", "id"),
               "survey_date": ("visit_date", "survey_date")}),
        _spec("sample", "edna_samples.csv",
              {"id", "pond_id", "visit_id", "sample_date"},
              {"id": ("sample_id", "id"), "sampler": ("sampler", "sampler_id")}),
        _spec("lab_result", "lab_results.csv",
              {"id", "sample_id", "analysis_date", "result"},
              {"id": ("result_id", "id"),
               "result": ("reported_result", "result"),
               "laboratory": ("laboratory", "laboratory_id")}),
    ),
    check_functions={"coverage": coverage, "timing": timing,
                     "methodology": methodology, "integrity": integrity},
    validation_status="ecologist_review_pending",
    taxon_pattern=r"great\s+crested\s+newts?|newts?|gcn|triturus(?:\s+cristatus)?",
    agent_context=(
        "Evidence is ponds, visits, eDNA samples and laboratory results. A "
        "pond eDNA result concerns that sample from that pond only. It says "
        "nothing about population size, terrestrial habitat or other ponds. A "
        "missing result is not a negative result."),
    guidance_sources=(
        {"title": "Natural England: great crested newts",
         "url": "https://www.gov.uk/guidance/great-crested-newts-advice-for-making-planning-decisions",
         "encoded": False},
        {"title": "Natural England Technical Advice Note WC1067 / NECR476 "
                   "(GCN eDNA monitoring protocol)",
         "url": "https://publications.naturalengland.org.uk/publication/6200035650568192",
         "encoded": True}),
)
