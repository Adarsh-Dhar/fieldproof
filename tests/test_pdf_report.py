"""Tests for the professional PDF audit report (Feature 6).

PDFs are generated from report.collect_report_data() — the same snapshot
the Markdown report uses — via ReportLab, and validated with PyMuPDF.
"""
import asyncio
from pathlib import Path

import fitz
import pytest

from demo import make_demo
from fieldproof import api, cli, config, pdf_report, store
from fastapi.testclient import TestClient


def _approve(message, run_id=None):
    return {"decision": "approve", "reviewer": "test ecologist",
            "acknowledge": True}


def _reject(message, run_id=None):
    return {"decision": "reject", "reviewer": "test ecologist",
            "comment": "evidence insufficient", "acknowledge": True}


@pytest.fixture(scope="module")
def audit_runs(tmp_path_factory):
    """Run real offline audits once; reuse the run ids across tests."""
    tmp = tmp_path_factory.mktemp("pdf_runs")
    old_projects, old_output = config.PROJECTS, config.OUTPUT
    old_root = make_demo.ROOT
    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    make_demo.ROOT = config.PROJECTS
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    make_demo.make("flawed", True)
    make_demo.make("clean", False)
    try:
        runs = {}
        runs["approved"] = asyncio.run(
            cli.audit("flawed", offline=True, decide=_approve))["run_id"]
        runs["clean"] = asyncio.run(
            cli.audit("clean", offline=True, decide=_approve))["run_id"]
        runs["pending"] = asyncio.run(cli.audit("clean", offline=True))["run_id"]
        runs["rejected"] = asyncio.run(
            cli.audit("flawed", offline=True, decide=_reject))["run_id"]
        # second decided flawed audit -> re-audit comparison vs 'approved'
        runs["reaudit"] = asyncio.run(
            cli.audit("flawed", offline=True, decide=_approve))["run_id"]
        yield runs
    finally:
        config.PROJECTS, config.OUTPUT = old_projects, old_output
        make_demo.ROOT = old_root


def _pdf_text(path) -> str:
    doc = fitz.open(str(path))
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def _build(run_id, **kw):
    return Path(pdf_report.build_pdf(run_id, **kw))


def _seed_minimal(run_id, decision="approve", offline=False,
                 incomplete=False):
    store.put(run_id, "meta", "project",
              {"folder": "seeded", "name": "Seeded Project",
               "lat": 52.0, "lon": -1.5, "as_of": "2026-12-01",
               "required_seasons": ["summer"],
               "files": {"report.md": {"sha256": "a" * 64, "bytes": 10,
                                       "type": "text"}},
               "evidence_manifest_sha256": "b" * 64})
    store.put(run_id, "meta", "approval",
              {"decision": decision, "reviewer": "seed reviewer",
               "timestamp": "2026-12-02T00:00:00+00:00",
               "comment": "seeded decision"})
    store.put(run_id, "meta", "offline", offline)
    store.put(run_id, "meta", "runtime",
              {"backend": {"version": "9.9.9", "build_sha": "deadbeef"},
               "started_at": "2026-12-01T00:00:00+00:00"})
    if incomplete:
        store.put(run_id, "check_status", "coverage_check", "partial")
    else:
        store.put(run_id, "check_status", "coverage_check", "ran")
    store.put(run_id, "claim", "C01",
              {"id": "C01", "quote": "No bats were recorded.", "page": 1})
    store.put(run_id, "verdict", "C01",
              {"verdict": "not_supported", "reasoning": "contradicted",
               "evidence_for": [], "evidence_against": ["OBS-1"]})
    store.put(run_id, "finding", "F-aaa",
              {"id": "F-aaa", "node": "timing", "rule": "NBW-WALK-START",
               "subject": "SV-1", "severity": "high", "status": "failed",
               "message": "walk started too early", "evidence": []})
    store.put(run_id, "action", "F-aaa",
              {"finding_id": "F-aaa", "type": "correct_timing",
               "priority": "high", "description": "delay walk start",
               "closing_test": "timing check passes", "status": "proposed"})
    store.put(run_id, "survey", "SV-1",
              {"id": "SV-1", "survey_date": "2026-06-01",
               "timezone": "Europe/London", "arrival_time": "20:00",
               "walk_start": "21:30", "walk_end": "23:00",
               "surveyor": "A. Ecologist"})


def test_pdf_signature_and_pages(audit_runs):
    path = _build(audit_runs["approved"])
    assert path.read_bytes().startswith(b"%PDF-")
    doc = fitz.open(str(path))
    assert len(doc) >= 3
    doc.close()


def test_cover_and_summary_content(audit_runs):
    text = _pdf_text(_build(audit_runs["approved"]))
    assert "Ecological Evidence Audit" in text
    assert "FIELDPROOF" in text
    assert "Approved by reviewer" in text
    assert "Executive summary" in text
    assert "Evidence audit" in text
    # offline run carries the scripted-mode warning
    assert "OFFLINE" in text or "scripted" in text.lower()


def test_all_claims_findings_and_evidence(audit_runs):
    run = audit_runs["approved"]
    text = _pdf_text(_build(run))
    n_claims = len(store.all_(run, "claim"))
    n_findings = len(store.all_(run, "finding"))
    assert n_claims >= 1 and n_findings >= 1
    for cid in store.all_(run, "claim"):
        assert cid in text
    for fid in store.all_(run, "finding"):
        assert fid in text
    # full-length SHA-256 evidence hashes are printed, not truncated
    assert "a" * 64 not in text  # seeded hash belongs to other runs
    man = store.get(run, "meta", "project") or {}
    sha = man.get("evidence_manifest_sha256")
    if sha:
        # table cells may wrap long hashes across lines — compare against
        # the whitespace-stripped text layer
        import re
        compact = re.sub(r"\s+", "", text)
        assert sha in compact


def test_pending_draft_watermark(audit_runs):
    text = _pdf_text(_build(audit_runs["pending"]))
    assert "DRAFT" in text
    assert "AWAITING HUMAN REVIEW" in text


def test_rejected_not_for_issue(audit_runs):
    text = _pdf_text(_build(audit_runs["rejected"]))
    assert "REJECTED" in text
    assert "NOT FOR ISSUE" in text


def test_incomplete_audit_notice(tmp_path):
    _seed_minimal("pdf-inc", incomplete=True)
    text = _pdf_text(_build("pdf-inc"))
    assert "INCOMPLETE AUDIT" in text
    assert "coverage_check" in text


def test_offline_disclaimer(tmp_path):
    _seed_minimal("pdf-off", offline=True)
    text = _pdf_text(_build("pdf-off"))
    assert "OFFLINE" in text
    assert "scripted" in text.lower()


def test_human_review_and_evidence_requests(tmp_path):
    _seed_minimal("pdf-rev")
    store.put("pdf-rev", "human_review_latest", "F-aaa",
              {"finding_id": "F-aaa", "decision": "confirm",
               "reviewer": "rev@x", "declared_role": "ecologist",
               "rationale": "checked against tracklog",
               "timestamp": "2026-12-03T00:00:00+00:00",
               "evidence_ids": []})
    store.put("pdf-rev", "evidence_request", "ER-1",
              {"id": "ER-1", "run_id": "pdf-rev", "finding_id": "F-aaa",
               "request_type": "supply_documentation",
               "description": "provide weather sheet",
               "reviewer": "rev@x", "created_at": "2026-12-03T01:00:00+00:00",
               "status": "open"})
    text = _pdf_text(_build("pdf-rev"))
    assert "confirm" in text
    assert "checked against tracklog" in text
    assert "ER-1" in text
    assert "provide weather sheet" in text


def test_reaudit_comparison_section(audit_runs):
    text = _pdf_text(_build(audit_runs["reaudit"]))
    assert "Re-audit comparison" in text
    assert audit_runs["approved"] in text


def test_geographic_map_present(audit_runs):
    text = _pdf_text(_build(audit_runs["approved"]))
    assert "Geographic assessment" in text
    assert "Projection:" in text
    assert "UTM zone" in text or "equirectangular" in text


def test_precise_locations_redacted_by_default(audit_runs):
    run = audit_runs["approved"]
    text = _pdf_text(_build(run))
    assert "excluded" in text
    # raw observation coordinates must not leak into the text layer
    for obs in store.all_(run, "observation").values():
        lat, lon = obs.get("lat"), obs.get("lon")
        if lat is not None and lon is not None:
            assert f"{lat},{lon}" not in text
            assert f"{lon},{lat}" not in text


def test_precise_locations_included_on_request(audit_runs):
    run = audit_runs["approved"]
    path = _build(run, include_precise_observation_locations=True)
    text = _pdf_text(path)
    assert "INCLUDED" in text or "included" in text
    # more vector drawing items than the redacted export (observation dots)
    doc = fitz.open(str(path))
    drawings = sum(len(p.get_drawings()) for p in doc)
    doc.close()
    path2 = _build(run)
    doc2 = fitz.open(str(path2))
    drawings2 = sum(len(p.get_drawings()) for p in doc2)
    doc2.close()
    assert drawings > drawings2


def test_large_report_paginates(tmp_path):
    run_id = "pdf-large"
    _seed_minimal(run_id)
    for i in range(60):
        fid = f"F-{i:03d}"
        store.put(run_id, "finding", fid,
                  {"id": fid, "node": "timing", "rule": "NBW-WALK-START",
                   "subject": f"SV-{i % 3 + 1}", "severity": "medium",
                   "status": "failed",
                   "message": f"planted finding number {i} with a reasonably "
                              "long explanatory message for pagination",
                   "evidence": []})
    path = _build(run_id)
    doc = fitz.open(str(path))
    assert len(doc) >= 5
    text = "\n".join(p.get_text() for p in doc)
    for i in (0, 30, 59):
        assert f"F-{i:03d}" in text
    doc.close()


def test_untrusted_text_is_escaped(tmp_path):
    run_id = "pdf-evil"
    _seed_minimal(run_id)
    store.put(run_id, "finding", "F-evil",
              {"id": "F-evil", "node": "timing", "rule": "X",
               "subject": "<script>alert(1)</script>",
               "severity": "low", "status": "failed",
               "message": "literal <b>markup</b> & 'quotes' — ünïcode ✓",
               "evidence": []})
    path = _build(run_id)  # must not raise
    text = _pdf_text(path)
    # escaped markup survives as literal text, proving it was not parsed
    assert "<b>markup</b>" in text
    assert "ünïcode" in text


def test_markdown_report_unchanged(audit_runs):
    from fieldproof import report as report_mod
    run = audit_runs["approved"]
    path = report_mod.build(run)
    text = Path(path).read_text()
    assert "FieldProof evidence audit" in text
    assert "## 8. Deterministic findings" in text


# ------------------------------------------------------------- API ----------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def test_pdf_endpoint_headers_and_signature(client):
    _seed_minimal("api-run")
    r = client.get("/runs/api-run/report.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "fieldproof-api-run.pdf" in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF-")
    # the coordinate-disclosure option is accepted as a query parameter
    r2 = client.get("/runs/api-run/report.pdf"
                    "?include_precise_observation_locations=true")
    assert r2.status_code == 200
    assert r2.content.startswith(b"%PDF-")


def test_pdf_endpoint_unknown_run_404(client):
    assert client.get("/runs/no-such-run/report.pdf").status_code == 404


def test_pdf_endpoint_creates_no_jobs(client):
    _seed_minimal("api-run2")
    before = dict(store.jobs())
    client.get("/runs/api-run2/report.pdf")
    assert store.jobs() == before


def test_pdf_endpoint_respects_internal_run_id(client):
    _seed_minimal("api-run3")
    r = client.get("/runs/api-run3/report.pdf")
    assert r.status_code == 200
    # the file lands inside the run's own output directory
    path = Path(config.OUTPUT) / "api-run3" / "audit_report.pdf"
    assert path.exists()
    # and no path traversal is possible
    r = client.get("/runs/..%2F..%2Fetc/report.pdf")
    assert r.status_code in (404, 422)


def test_markdown_endpoint_still_works(client):
    _seed_minimal("api-run4")
    r = client.get("/runs/api-run4/report")
    assert r.status_code == 200
    assert "FieldProof evidence audit" in r.text
