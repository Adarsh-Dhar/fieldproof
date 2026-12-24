"""Tests for GET /runs/{run_id}/compare — the re-audit comparison payload."""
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


def finding(fid, node="timing", message="issue", evidence=()):
    return {"id": fid, "node": node, "rule": "NBW-WALK-START",
            "subject": "SV-1", "severity": "high", "status": "failed",
            "message": message, "evidence": list(evidence)}


def seed_runs():
    """Two decided runs of project 'cp': 'cmp-prev' (approved baseline) and
    'cmp-new' (the run under comparison)."""
    prev_files = {"a.txt": {"sha256": "aaa", "bytes": 1, "type": "text"},
                  "b.csv": {"sha256": "bbb", "bytes": 2, "type": "csv"}}
    new_files = {"a.txt": {"sha256": "aaa", "bytes": 1, "type": "text"},
                 "b.csv": {"sha256": "ccc", "bytes": 3, "type": "csv"}}

    store.put("cmp-prev", "meta", "project",
              {"folder": "cp", "files": prev_files})
    store.put("cmp-prev", "done", "done",
              {"project": "cp", "decision": "approve"})
    store.put("cmp-prev", "check_status", "timing_check", "ran")
    for fid, msg in (("F-res", "walk too early"), ("F-open", "still broken"),
                     ("F-noclose", "no closing test"), ("F-unv", "check absent")):
        node = "coverage" if fid == "F-unv" else "timing"
        store.put("cmp-prev", "finding", fid,
                  finding(fid, node=node, message=msg))
    store.put("cmp-prev", "action", "F-res", {
        "finding_id": "F-res", "type": "correct_timing", "priority": "high",
        "description": "fix walk start", "depends_on": [],
        "closing_test": "timing check passes", "status": "proposed"})
    store.put("cmp-prev", "verdict", "C01", {"verdict": "supported"})

    store.put("cmp-new", "meta", "project",
              {"folder": "cp", "files": new_files})
    store.put("cmp-new", "check_status", "timing_check", "ran")
    # F-open still present; F-new is brand new; F-res/F-noclose/F-unv gone
    store.put("cmp-new", "finding", "F-open", finding("F-open", message="still broken"))
    store.put("cmp-new", "finding", "F-new", finding("F-new", message="brand new"))
    store.put("cmp-new", "verdict", "C01", {"verdict": "not_supported"})
    store.put("cmp-new", "verdict", "C02", {"verdict": "supported",
                                            "disputed": True})


def test_unknown_run_404(client):
    assert client.get("/runs/no-such-run/compare").status_code == 404


def test_no_previous_run(client):
    store.put("solo", "meta", "project", {"folder": "solo-proj", "files": {}})
    r = client.get("/runs/solo/compare")
    assert r.status_code == 200
    body = r.json()
    assert body["has_comparison"] is False
    assert body["comparison"] == {}


def test_comparison_payload(client):
    seed_runs()
    r = client.get("/runs/cmp-new/compare")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_id"] == "cmp-new"
    assert body["project"] == "cp"
    assert body["has_comparison"] is True
    c = body["comparison"]
    assert c["previous_run"] == "cmp-prev"
    assert c["previous_decision"] == "approve"

    # F-res had a closing test and its check ran clean -> resolved
    assert "walk too early" in c["resolved"]
    # F-noclose disappeared without a closing test -> requires review
    assert "no closing test" in c["requires_review"]
    # F-unv's check never ran in the new run -> unverified
    assert "check absent" in c["unverified"]
    # F-open persists; F-new is new
    assert "still broken" in c["still_open"]
    assert "brand new" in c["new"]

    # changed evidence file detected via manifest hashes
    assert c["changed_files"] == ["b.csv"]

    # verdict flip C01 supported -> not_supported; C02 disputed
    vc = {v["claim"]: v for v in c["verdict_changes"]}
    assert vc["C01"] == {"claim": "C01", "was": "supported",
                         "now": "not_supported"}
    assert "C02" in c["disputed"]

    # every previous finding produced an action outcome
    outcomes = {o["finding_id"]: o for o in c["action_outcomes"]}
    assert set(outcomes) == {"F-res", "F-open", "F-noclose", "F-unv"}
    assert outcomes["F-res"]["result"] == "resolved"
    assert outcomes["F-open"]["result"] == "still_open"
    assert outcomes["F-noclose"]["result"] == "requires_review"
    assert outcomes["F-unv"]["result"] == "unverified"


def test_compare_creates_no_jobs(client):
    seed_runs()
    before = dict(store.jobs())
    client.get("/runs/cmp-new/compare")
    assert store.jobs() == before
