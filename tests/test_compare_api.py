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
        ev = ["EV-1"] if fid == "F-res" else []
        store.put("cmp-prev", "finding", fid,
                  finding(fid, node=node, message=msg, evidence=ev))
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
    assert vc["C01"]["was"] == "supported"
    assert vc["C01"]["now"] == "not_supported"
    assert "evidence" in vc["C01"] and "disputed" in vc["C01"]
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


def test_finding_diffs_structured(client):
    seed_runs()
    c = client.get("/runs/cmp-new/compare").json()["comparison"]
    diffs = {d["finding_id"]: d for d in c["finding_diffs"]}
    assert set(diffs) == {"F-res", "F-open", "F-noclose", "F-unv", "F-new"}

    res = diffs["F-res"]
    assert res["outcome"] == "resolved"
    assert res["rule"] == "NBW-WALK-START" and res["subject"] == "SV-1"
    assert res["severity"] == "high" and res["message"] == "walk too early"
    assert res["previous_run"] == "cmp-prev" and res["current_run"] is None
    assert res["previous_finding"]["id"] == "F-res"
    assert res["current_finding"] is None
    assert res["evidence"] == ["EV-1"]           # evidence IDs retained
    assert res["action_type"] == "correct_timing"
    assert res["closing_test"] == "timing check passes"
    assert res["closing_test_result"] == "passed"
    assert res["reason"]                          # human-readable reason
    assert res["link_run"] == "cmp-prev"          # resolved -> baseline run
    assert res["link_finding"] == "F-res"

    op = diffs["F-open"]
    assert op["outcome"] == "still_open"
    assert op["current_run"] == "cmp-new"
    assert op["current_finding"]["id"] == "F-open"
    assert op["link_run"] == "cmp-new"            # still open -> current run

    new = diffs["F-new"]
    assert new["outcome"] == "new"
    assert new["previous_run"] is None
    assert new["current_run"] == "cmp-new"
    assert new["previous_finding"] is None
    assert new["link_run"] == "cmp-new"

    unv = diffs["F-unv"]
    assert unv["outcome"] == "unverified"
    assert unv["closing_test_result"] is None


def test_baseline_metadata_exposed(client):
    seed_runs()
    store.put("cmp-prev", "meta", "approval",
              {"decision": "approve", "reviewer": "ecologist",
               "timestamp": "2026-01-01T00:00:00+00:00"})
    store.put("cmp-prev", "meta", "project",
              {**(store.get("cmp-prev", "meta", "project") or {}),
               "evidence_manifest_sha256": "manifest-prev"})
    store.put("cmp-new", "meta", "project",
              {**(store.get("cmp-new", "meta", "project") or {}),
               "evidence_manifest_sha256": "manifest-new"})
    store.put("cmp-new", "meta", "offline", True)
    c = client.get("/runs/cmp-new/compare").json()["comparison"]
    b = c["baseline"]
    assert b["previous"]["run_id"] == "cmp-prev"
    assert b["current"]["run_id"] == "cmp-new"
    assert b["previous"]["decision"] == "approve"
    assert b["previous"]["decided_at"] == "2026-01-01T00:00:00+00:00"
    assert b["previous"]["manifest_sha256"] == "manifest-prev"
    assert b["current"]["manifest_sha256"] == "manifest-new"
    assert b["current"]["mode"] == "offline"
    assert b["current"]["api_run_id"] == "cmp-new"


def test_changed_file_details(client):
    seed_runs()
    # add an added file (only in new) and a removed file (only in prev)
    prev_files = dict(store.get("cmp-prev", "meta", "project")["files"])
    prev_files["old-only.csv"] = {"sha256": "ddd", "bytes": 9, "type": "csv"}
    store.put("cmp-prev", "meta", "project",
              {"folder": "cp", "files": prev_files})
    new_files = dict(store.get("cmp-new", "meta", "project")["files"])
    new_files["new-only.csv"] = {"sha256": "eee", "bytes": 4, "type": "csv"}
    store.put("cmp-new", "meta", "project",
              {"folder": "cp", "files": new_files})
    c = client.get("/runs/cmp-new/compare").json()["comparison"]
    details = {d["filename"]: d for d in c["changed_file_details"]}
    assert details["b.csv"]["change_type"] == "modified"
    assert details["b.csv"]["previous_sha256"] == "bbb"
    assert details["b.csv"]["current_sha256"] == "ccc"
    assert details["b.csv"]["previous_bytes"] == 2
    assert details["b.csv"]["current_bytes"] == 3
    assert details["new-only.csv"]["change_type"] == "added"
    assert details["new-only.csv"]["previous_sha256"] is None
    assert details["new-only.csv"]["current_sha256"] == "eee"
    assert details["old-only.csv"]["change_type"] == "removed"
    assert details["old-only.csv"]["current_sha256"] is None
    assert sorted(c["changed_files"]) == ["b.csv", "new-only.csv",
                                           "old-only.csv"]


def test_rejected_and_cross_project_runs_not_baseline(client):
    """A newer rejected run and a newer approved run of ANOTHER project must
    not replace the latest approved same-project baseline."""
    seed_runs()
    # newer rejected run of the same project — must be ignored
    store.put("cmp-rej", "done", "done",
              {"project": "cp", "decision": "reject"})
    # newer approved run of a different project — must be ignored
    store.put("other-ok", "done", "done",
              {"project": "other", "decision": "approve"})
    c = client.get("/runs/cmp-new/compare").json()["comparison"]
    assert c["previous_run"] == "cmp-prev"
    assert c["baseline"]["previous"]["run_id"] == "cmp-prev"


def test_ai_only_finding_requires_review(client):
    """An AI-produced finding that disappears cannot auto-resolve just
    because a later audit completed — it needs human review."""
    store.put("ai-prev", "meta", "project", {"folder": "aip", "files": {}})
    store.put("ai-prev", "done", "done",
              {"project": "aip", "decision": "approve"})
    store.put("ai-prev", "finding", "F-ai", {
        "id": "F-ai", "node": "claim", "rule": "CLAIM-Q",
        "subject": "C01 wording", "severity": "medium",
        "status": "failed", "message": "claim overstates evidence",
        "evidence": []})
    store.put("ai-prev", "action", "F-ai", {
        "finding_id": "F-ai", "type": "correct_wording",
        "closing_test": "re-audit clean", "status": "proposed"})
    store.put("ai-new", "meta", "project", {"folder": "aip", "files": {}})
    store.put("ai-new", "check_status", "claim_audit", "ran")
    c = client.get("/runs/ai-new/compare").json()["comparison"]
    assert "claim overstates evidence" in c["requires_review"]
    assert "claim overstates evidence" not in c["resolved"]
    diff = {d["finding_id"]: d for d in c["finding_diffs"]}["F-ai"]
    assert diff["outcome"] == "requires_review"
    assert diff["closing_test_result"] == "requires_review"
    # a human disposition resolves it on a subsequent comparison — the
    # disposition must carry reviewer, note, timestamp and resolvable
    # evidence IDs in the current run's snapshot
    store.put("ai-new", "evidence", "EV-1", {"kind": "evidence"})
    store.put("ai-new", "disposition", "F-ai",
              {"decision": "resolved", "reviewer": "ecologist",
               "note": "verified on site", "timestamp": "2026-01-02T00:00:00+00:00",
               "evidence_ids": ["EV-1"]})
    c = client.get("/runs/ai-new/compare").json()["comparison"]
    assert "claim overstates evidence" in c["resolved"]


def test_deterministic_closing_test_rerun(client, monkeypatch):
    """The deterministic check is re-executed: if it still emits the same
    rule+subject the finding cannot resolve."""
    from fieldproof import checks
    seed_runs()
    monkeypatch.setitem(checks.CHECKS, "timing", lambda run: [
        {"rule": "NBW-WALK-START", "subject": "SV-1"}])
    c = client.get("/runs/cmp-new/compare").json()["comparison"]
    assert "walk too early" in c["requires_review"]
    assert "walk too early" not in c["resolved"]
    rec = store.get("cmp-new", "close_test", "F-res")
    assert rec["result"] == "failed"


def test_close_test_records_idempotent(client):
    seed_runs()
    client.get("/runs/cmp-new/compare")
    first = {k: store.get("cmp-new", "close_test", k)
             for k in ("F-res", "F-noclose", "F-unv")}
    r2 = client.get("/runs/cmp-new/compare")
    assert r2.status_code == 200
    second = {k: store.get("cmp-new", "close_test", k)
              for k in ("F-res", "F-noclose", "F-unv")}
    assert first == second
    # repeated comparisons return identical outcomes
    c1 = client.get("/runs/cmp-new/compare").json()["comparison"]
    c2 = client.get("/runs/cmp-new/compare").json()["comparison"]
    assert c1["finding_diffs"] == c2["finding_diffs"]
