"""England great crested newt pond eDNA: evidence-audit prototype (sourced checks, pending ecologist review)."""
from datetime import date, timedelta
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
            ("accreditation", "quality assurance", "iso 17025", "ukas")),
        "GCN-REPORT-PROTOCOL": (
            "how samples were collected, preserved and submitted to the "
            "laboratory",
            ("sample volume", "preserv", "storage", "chain of custody",
             "filtration", "ethanol"))})
    out += _sampling_window(run)
    out += _pond_resample(run)
    out += _lab_turnaround(run)
    out += _sample_protocol(run)
    out += _lab_method(run)
    out += _subsamples(run)
    out += _lab_qc(run)
    return out + c.protocol_not_assessed(
        "GCN-PROTOCOL-NOT-ASSESSED",
        "whether the laboratory's internal quality control was adequate "
        "is professional judgement; FieldProof checks the QC evidence "
        "supplied, it does not validate the laboratory's quality system")


def _sample_protocol(run):
    """WC1067 App.5 field protocol: 20 x 30 mL sub-samples pooled per pond,
    preserved in ethanol.

    The pooled volume (~600 mL), sub-sample count and preservative are
    optional evidence fields; absence is a review item, recorded values
    that contradict the protocol are flagged for ecologist review.
    """
    out = []
    for s in records(run, "sample"):
        count = checks.number(s.get("subsample_count"))
        volume = checks.number(s.get("sample_volume_ml"))
        preservative = c.val(s, "preservative").lower()
        missing = [f for f, v in (("subsample_count", count),
                                  ("sample_volume_ml", volume),
                                  ("preservative", preservative)) if not v]
        if missing:
            out.append(checks.review(
                "methodology", "GCN-SAMPLE-PROTOCOL", s["id"], "medium",
                f"{s['id']}: WC1067 sampling detail not recorded: "
                f"{', '.join(missing)}; the protocol expects 20 sub-samples "
                "of 30 mL pooled and ethanol preservation",
                [s["id"]]))
        if count is not None and count != 20:
            out.append(checks.review(
                "methodology", "GCN-SUBSAMPLES", s["id"], "medium",
                f"{s['id']}: {count:g} sub-samples recorded; WC1067 App.5 "
                "expects 20 sub-samples per pond", [s["id"]]))
        if preservative and "ethanol" not in preservative:
            out.append(checks.review(
                "methodology", "GCN-PRESERVATION", s["id"], "medium",
                f"{s['id']}: preservative {c.val(s, 'preservative')!r} is "
                "not ethanol-based; WC1067 App.5 specifies ethanol "
                "preservation", [s["id"]]))
    return out


def _lab_method(run):
    """WC1067 App.5: results must come from the prescribed laboratory
    method; the method used is optional evidence — absence is a review
    item so an ecologist can confirm the laboratory followed the protocol.
    """
    return [checks.review(
                "methodology", "GCN-LAB-METHOD", r["id"], "medium",
                f"{r['id']}: laboratory method not recorded; WC1067 App.5 "
                "requires analysis by the prescribed eDNA protocol",
                [r["id"]])
            for r in records(run, "lab_result")
            if not c.val(r, "method")]


def _pond_resample(run):
    """WC1067 App.5 protocol: a single sampling visit per pond per season.

    A pond with more than one eDNA sample dated inside the published
    window is flagged for review — replicate samples may be legitimate
    (e.g. QC or multi-year programmes) but need ecologist confirmation.
    """
    by_pond = {}
    for s in records(run, "sample"):
        day = c.parse_date(s.get("sample_date"))
        if day is not None and _in_edna_window(day):
            by_pond.setdefault(c.val(s, "pond_id"), []).append(s["id"])
    return [checks.review(
                "methodology", "GCN-POND-RESAMPLE", pond, "medium",
                f"Pond {pond} has {len(ids)} eDNA samples inside the "
                "sampling window; the WC1067 protocol expects a single "
                "sample per pond per season — confirm the survey design",
                ids)
            for pond, ids in by_pond.items() if len(ids) > 1]


def _lab_turnaround(run):
    """WC1067 App.5: samples should reach the laboratory promptly.

    The advice note expects laboratory analysis within 10 working days of
    sample receipt; measured here as analysis_date minus sample_date in
    working days. Flagged for review, not failed — courier and batching
    practice vary.
    """
    samples = {c.src(s): s for s in records(run, "sample")}
    out = []
    for r in records(run, "lab_result"):
        s = samples.get(c.val(r, "sample_id"))
        if s is None:
            continue
        taken, analysed = c.parse_date(s.get("sample_date")), \
            c.parse_date(r.get("analysis_date"))
        if taken is None or analysed is None:
            continue
        working = _working_days_between(taken, analysed)
        if working is not None and working > 10:
            out.append(checks.review(
                "methodology", "GCN-LAB-TURNAROUND", r["id"], "medium",
                f"{r['id']}: {working} working days between sampling and "
                "analysis; the WC1067 protocol expects prompt laboratory "
                "analysis (about 10 working days)",
                [r["id"], s["id"]]))
    return out


def _working_days_between(start: date, end: date):
    """Weekday count in (start, end]; None if end precedes start."""
    if end < start:
        return None
    days, cur = 0, start
    while cur < end:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            days += 1
    return days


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


def _subsamples(run):
    """WC1067 App.5: 20 sub-samples are taken around the pond margin;
    their spatial distribution is part of the protocol. Sub-sample
    records are optional evidence — internal consistency is checked and
    missing distribution detail is a review item, never assumed fine.
    """
    out = []
    subs = records(run, "edna_subsample")
    if not subs:
        return out
    by_sample = {}
    for s in subs:
        by_sample.setdefault(c.val(s, "sample_id"), []).append(s)
        num = c.val(s, "subsample_number")
        vol = checks.number(s.get("volume_ml"))
        if vol is not None and vol < 0:
            out.append(checks.finding(
                "methodology", "GCN-SUBSAMPLE-VOLUME", s["id"], "medium",
                f"{s['id']}: volume_ml {vol:g} is negative", [s["id"]]))
        elif c.val(s, "volume_ml") and vol is None:
            out.append(checks.finding(
                "methodology", "GCN-SUBSAMPLE-VOLUME", s["id"], "medium",
                f"{s['id']}: volume_ml {c.val(s, 'volume_ml')!r} is not "
                "a number", [s["id"]]))
        if not any(c.val(s, f) for f in
                   ("pond_segment", "bearing_degrees", "latitude",
                    "longitude")):
            out.append(checks.review(
                "methodology", "GCN-SUBSAMPLE-DIST", s["id"], "medium",
                f"{s['id']}: no pond segment, bearing or coordinates; "
                "the sub-sample's position around the margin cannot be "
                "verified", [s["id"]]))
    for sample_id, rows in by_sample.items():
        seen = {}
        for s in rows:
            num = c.val(s, "subsample_number")
            if num:
                if num in seen:
                    out.append(checks.finding(
                        "methodology", "GCN-SUBSAMPLE-NUMBER", s["id"],
                        "high",
                        f"{s['id']}: subsample_number {num!r} is reused "
                        f"within sample {sample_id!r}",
                        [s["id"], seen[num]]))
                seen.setdefault(num, s["id"])
    return out


def _lab_qc(run):
    """Laboratory internal QC records.

    FieldProof checks the QC evidence supplied — it does not validate
    the laboratory's quality system. Failed or invalid controls are
    review-required and a negative detection resting on them cannot be
    silently accepted.
    """
    out = []
    qcs = records(run, "lab_qc")
    results = {c.src(r): r for r in records(run, "lab_result")}
    if not qcs:
        return [checks.review(
            "methodology", "GCN-LAB-QC", "site", "medium",
            "No laboratory internal QC records were supplied; the "
            "laboratory's quality control cannot be assessed from the "
            "evidence")]
    for q in qcs:
        if not (c.val(q, "result_id") or c.val(q, "lab_batch_id")):
            out.append(checks.review(
                "methodology", "GCN-LAB-QC", f"{q['id']}:reference",
                "medium",
                f"{q['id']}: QC record references neither a result nor "
                "a laboratory batch", [q["id"]]))
        status = c.val(q, "qc_status").lower()
        observed = c.val(q, "observed_outcome").lower()
        expected = c.val(q, "expected_outcome").lower()
        failed = status in ("failed", "invalid", "fail") \
            or (expected and observed and expected != observed)
        if failed:
            res = results.get(c.val(q, "result_id"))
            warn = ""
            if res is not None and c.val(res, "result").lower() \
                    in NEGATIVE:
                warn = ("; the linked result is recorded as negative — "
                        "it cannot be silently accepted")
            out.append(checks.review(
                "methodology", "GCN-LAB-QC", f"{q['id']}:outcome",
                "high",
                f"{q['id']}: QC {c.val(q, 'qc_name') or q['id']} did not "
                f"meet its expected outcome ({expected or '?'} vs "
                f"{observed or '?'}){warn}", [q["id"]]))
    return out


def integrity(run):
    out = c.unique_ids(run, "GCN-ID", ("pond", "survey", "sample",
                                       "lab_result", "edna_subsample",
                                       "lab_qc"))
    out += c.links(run, "GCN-LINK", "edna_subsample", "sample_id",
                   "sample")
    # lab_qc may reference a result or batch instead of a sample; only a
    # non-empty sample_id that resolves to nothing is a broken link.
    known_samples = {c.src(s) for s in records(run, "sample")} - {""}
    out += [checks.finding("integrity", "GCN-LINK", q["id"], "high",
                           f"{q['id']}: sample_id "
                           f"{c.val(q, 'sample_id')!r} does not match "
                           "any eDNA sample", [q["id"]])
            for q in records(run, "lab_qc")
            if c.val(q, "sample_id")
            and c.val(q, "sample_id") not in known_samples]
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


def _spec(kind, filename, required, extra=None, optional=False):
    aliases = {k: (k,) for k in required}
    aliases.update(extra or {})
    return TableSpec(kind, filename, frozenset(required), aliases,
                     optional)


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
              {"id": ("sample_id", "id"), "sampler": ("sampler", "sampler_id"),
               "sample_volume_ml": ("sample_volume_ml", "sample_volume",
                                    "volume_ml", "pooled_volume_ml"),
               "subsample_count": ("subsample_count", "subsamples",
                                   "number_of_subsamples"),
               "preservative": ("preservative", "preservation",
                                "preservation_method", "fixative")}),
        _spec("lab_result", "lab_results.csv",
              {"id", "sample_id", "analysis_date", "result"},
              {"id": ("result_id", "id"),
               "result": ("reported_result", "result"),
               "laboratory": ("laboratory", "laboratory_id"),
               "method": ("method", "laboratory_method",
                          "analysis_method", "lab_method")}),
        _spec("edna_subsample", "edna_subsamples.csv",
              {"id", "sample_id"}, {
                  "id": ("subsample_id", "id"),
                  "sample_id": ("sample_id", "sample"),
                  "subsample_number": ("subsample_number", "number",
                                       "subsample_no"),
                  "collection_time": ("collection_time", "collected_at",
                                      "time"),
                  "pond_segment": ("pond_segment", "segment"),
                  "bearing_degrees": ("bearing_degrees", "bearing"),
                  "lat": ("lat", "latitude"),
                  "lon": ("lon", "longitude", "lng"),
                  "volume_ml": ("volume_ml", "volume"),
                  "container_id": ("container_id", "container"),
                  "collector": ("collector", "sampler", "observer_id"),
                  "evidence_file_ref": ("evidence_file_ref",
                                        "evidence_ref", "photo_ref")},
              optional=True),
        _spec("lab_qc", "lab_qc.csv", {"id"}, {
            "id": ("qc_id", "id"),
            "lab_batch_id": ("lab_batch_id", "batch_id"),
            "result_id": ("result_id", "lab_result_id"),
            "sample_id": ("sample_id", "sample"),
            "qc_type": ("qc_type", "type"),
            "qc_name": ("qc_name", "name", "control_name"),
            "expected_outcome": ("expected_outcome", "expected"),
            "observed_outcome": ("observed_outcome", "observed"),
            "qc_status": ("qc_status", "status"),
            "replicate_number": ("replicate_number", "replicate"),
            "control_reference": ("control_reference", "control_ref"),
            "lab_report_ref": ("lab_report_ref", "report_reference",
                               "report_ref"),
            "notes": ("notes", "note")}, optional=True),
    ),
    check_functions={"coverage": coverage, "timing": timing,
                     "methodology": methodology, "integrity": integrity},
    validation_status="ecologist_review_pending",
    protocol_rules_encoded=True,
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
