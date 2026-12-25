"""API tests for GET /dashboard — read-only aggregation over projects,
runs, findings, reviews and evidence requests."""
import json

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def make_project(pid, meta=None):
    d = config.PROJECTS / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(json.dumps(
        meta if meta is not None else {
            "name": f"Site {pid}", "lat": 52.0, "lon": -1.5,
            "jurisdiction": "England", "survey_type": "NBW",
            "data_classification": "real"}))
    return d


def add_run(pid, internal, *, findings=None, claims=None, verdicts=None,
            reviews=None, requests=None, approval=None, runtime=None,
            done=True):
    """Fabricate a stored audit run for project `pid`."""
    store.put(internal, "meta", "project",
              {"folder": pid, "name": f"Site {pid}"})
    store.put(internal, "meta", "runtime", runtime or {
        "mode": "offline", "started_at": "2026-12-20T10:00:00+00:00"})
    for fid, sev in (findings or {}).items():
        store.put(internal, "finding", fid,
                  {"id": fid, "severity": sev, "message": "m"})
    for cid in (claims or []):
        store.put(internal, "claim", cid, {"claim_id": cid})
    for cid, v in (verdicts or {}).items():
        store.put(internal, "verdict", cid, {"verdict": v})
    for fid in (reviews or []):
        store.put(internal, "human_review_latest", fid, {"finding_id": fid})
    for rid, status in (requests or {}).items():
        store.put(internal, "evidence_request", rid,
                  {"id": rid, "status": status})
    if approval is not None:
        store.put(internal, "meta", "approval", approval)
    if done:
        store.put(internal, "done", "done",
                  {"project": pid, "decision":
                   (approval or {}).get("decision", "approve")})
    return internal


def add_job(api_id, pid, internal=None, status="finished", **extra):
    rec = {"api_run_id": api_id, "project": pid, "status": status,
           "mode": "offline", "run_id": internal, **extra}
    store.put(api_id, "job", "job", rec)
    return rec


def dashboard(client):
    r = client.get("/dashboard")
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_dashboard(client):
    d = dashboard(client)
    assert d["projects"] == []
    assert d["recent_runs"] == []
    s = d["summary"]
    assert s["projects"] == 0 and s["total_audits"] == 0
    assert s["severity_counts"] == {"critical": 0, "high": 0,
                                    "medium": 0, "low": 0}
    assert d["generated_at"]


def test_project_without_runs(client):
    make_project("p1")
    d = dashboard(client)
    assert d["summary"]["projects"] == 1
    assert d["summary"]["total_audits"] == 0
    assert d["projects"][0]["latest_run"] is None
    assert d["projects"][0]["run_count"] == 0


def test_completed_audit_aggregation(client):
    make_project("p1")
    internal = add_run("p1", "run1",
                       findings={"F1": "critical", "F2": "high",
                                 "F3": "medium", "F4": "low"},
                       claims=["C1", "C2"],
                       verdicts={"C1": "supported", "C2": "not_supported"},
                       reviews=["F1"],
                       requests={"R1": "open", "R2": "fulfilled"},
                       approval={"decision": "approve", "reviewer": "ecol"})
    add_job("job1", "p1", internal, status="finished", decision="approve")
    d = dashboard(client)
    s = d["summary"]
    assert s["total_audits"] == 1 and s["completed_audits"] == 1
    assert s["latest_findings"] == 4
    assert s["pending_reviews"] == 3  # F2..F4 lack human_review_latest
    assert s["open_evidence_requests"] == 1
    assert s["severity_counts"] == {"critical": 1, "high": 1,
                                    "medium": 1, "low": 1}
    run = d["projects"][0]["latest_run"]
    assert run["api_run_id"] == "job1" and run["run_id"] == "run1"
    assert run["status"] == "finished" and run["mode"] == "offline"
    assert run["decision"] == "approve"
    assert run["findings"] == 4 and run["claims"] == 2
    assert run["verdict_counts"] == {"supported": 1, "not_supported": 1}
    assert run["pending_reviews"] == 3
    assert run["open_evidence_requests"] == 1


def test_awaiting_approval_and_failed_counts(client):
    make_project("p1")
    make_project("p2")
    make_project("p3")
    i1 = add_run("p1", "r1")
    add_job("j1", "p1", i1, status="awaiting_approval")
    i2 = add_run("p2", "r2")
    add_job("j2", "p2", i2, status="failed", error="boom")
    d = dashboard(client)
    s = d["summary"]
    assert s["awaiting_approval"] == 1
    assert s["failed_audits"] == 1
    assert s["completed_audits"] == 0
    by_id = {p["id"]: p for p in d["projects"]}
    assert by_id["p1"]["latest_run"]["status"] == "awaiting_approval"
    assert by_id["p2"]["latest_run"]["status"] == "failed"


def test_only_latest_completed_run_counts_findings(client):
    make_project("p1")
    add_run("p1", "old", findings={"F1": "critical", "F2": "high"})
    add_job("jold", "p1", "old", status="finished")
    add_run("p1", "new", findings={"F9": "low"})
    add_job("jnew", "p1", "new", status="finished")
    d = dashboard(client)
    s = d["summary"]
    # Latest completed run has 1 finding — history is not double counted.
    assert s["total_audits"] == 2
    assert s["latest_findings"] == 1
    assert s["severity_counts"] == {"critical": 0, "high": 0,
                                    "medium": 0, "low": 1}
    # …but both runs still appear in recent activity.
    assert len(d["recent_runs"]) == 2


def test_latest_completed_used_when_latest_run_failed(client):
    make_project("p1")
    add_run("p1", "good", findings={"F1": "high"})
    add_job("jgood", "p1", "good", status="finished")
    add_run("p1", "bad", findings={"F2": "critical"})
    add_job("jbad", "p1", "bad", status="failed")
    d = dashboard(client)
    assert d["summary"]["latest_findings"] == 1
    assert d["summary"]["severity_counts"]["high"] == 1
    assert d["projects"][0]["latest_run"]["run_id"] == "bad"


def test_project_isolation(client):
    make_project("pa")
    make_project("pb")
    add_run("pa", "ra", findings={"F1": "critical"})
    add_job("ja", "pa", "ra", status="finished")
    add_run("pb", "rb", findings={"F2": "low", "F3": "low"})
    add_job("jb", "pb", "rb", status="finished")
    d = dashboard(client)
    assert d["summary"]["latest_findings"] == 3
    runs = {r["project"]: r for r in d["recent_runs"]}
    assert runs["pa"]["findings"] == 1
    assert runs["pb"]["findings"] == 2


def test_demo_marker_and_malformed_project(client):
    make_project("demo_flawed_ab12",
                 meta={"name": "Demo", "fieldproof_demo": True,
                       "demo_scenario": "flawed",
                       "data_classification": "synthetic"})
    # A project whose project.json is not valid JSON must not break others.
    bad = config.PROJECTS / "broken"
    bad.mkdir()
    (bad / "project.json").write_text("{not json")
    make_project("real1")
    d = dashboard(client)
    assert d["summary"]["projects"] == 3
    assert d["summary"]["demo_projects"] == 1
    by_id = {p["id"]: p for p in d["projects"]}
    assert by_id["demo_flawed_ab12"]["is_demo"] is True
    assert by_id["demo_flawed_ab12"]["demo_scenario"] == "flawed"
    assert by_id["real1"]["is_demo"] is False
    # Synthetic classification alone does not imply a demo badge.
    make_project("synth", meta={"name": "S", "data_classification":
                                "synthetic"})
    d2 = dashboard(client)
    by_id2 = {p["id"]: p for p in d2["projects"]}
    assert by_id2["synth"]["is_demo"] is False


def test_dashboard_is_read_only(client):
    make_project("p1")
    add_run("p1", "r1", findings={"F1": "low"})
    add_job("j1", "p1", "r1", status="finished")
    before = store.jobs()
    dashboard(client)
    assert store.jobs() == before


def test_recent_runs_sorted_newest_first(client):
    make_project("p1")
    add_run("p1", "old", runtime={"mode": "offline",
                                 "started_at": "2026-01-01T00:00:00+00:00"})
    add_job("jold", "p1", "old", status="finished")
    add_run("p1", "new", runtime={"mode": "live",
                                 "started_at": "2026-12-01T00:00:00+00:00"})
    add_job("jnew", "p1", "new", status="finished", mode="live")
    d = dashboard(client)
    assert [r["run_id"] for r in d["recent_runs"]] == ["new", "old"]
