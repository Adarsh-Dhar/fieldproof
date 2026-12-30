"""Rulebook verification integrated into the audit lifecycle.

Covers: /methodology reporting sidecar-backed verification, the
administrator sign-off endpoint, run-time rulebook snapshots, report
rendering from the snapshot, and the production approval gate.
"""
import asyncio
import json
import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, cli, config, store
from fieldproof.auth import sessions as auth_sessions
from fieldproof.auth import users as auth_users
from fieldproof.surveys import verification
from fieldproof.surveys.registry import DEFAULT_ID


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(config, "RULEBOOK_SIGNOFF_DIR",
                        tmp_path / "rulebook_signoffs")
    monkeypatch.setattr(make_demo, "ROOT", tmp_path / "projects")
    monkeypatch.setattr(api, "API_KEY", "")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    make_demo.make("clean", False)
    return tmp_path


def _client():
    return TestClient(api.app)


def _mkuser(email, role):
    user = auth_users.create_user(
        full_name=email.split("@")[0], email=email,
        password="correct-horse-1234", role=role)
    return user, auth_sessions.create_session(user)["token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _rulebook(path: Path, status: str = "verified") -> Path:
    path.write_text(yaml.safe_dump({
        "meta": {
            "name": "Test rulebook",
            "jurisdiction": "England",
            "survey_type": "NBW",
            "verification_status": status,
            "verified_by": None,
            "verified_at": None,
        },
        "rules": [{"id": "R-1", "description": "test rule"}],
    }))
    return path


def _signoff(path: Path, recorded_by: str) -> dict:
    return {
        "reviewer_name": "Dr A. Ecologist",
        "professional_registration": "IEEM reg. 12345",
        "verified_at": "2026-01-31",
        "rulebook_sha256": verification.rulebook_sha256(path),
        "signoff_ref": "signed-review.pdf archived 2026-02-01",
        "recorded_by": recorded_by,
        "review_decision": "approved",
    }


def test_methodology_reports_unverified_rulebook(sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml", status="pending_review")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    c = _client()
    r = c.get("/methodology")
    assert r.status_code == 200
    body = r.json()
    assert body["verification_status"] == "unverified"
    assert body["professionally_verified"] is False
    assert body["verification"]["verified"] is False
    assert any("pending_review" in p
               for p in body["verification"]["problems"])


def test_methodology_reports_verified_with_matching_sidecar(
        sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml", status="verified")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    admin, _ = _mkuser("admin@example.com", "administrator")
    verification.write_signoff(rb, _signoff(rb, admin["user_id"]))
    body = _client().get("/methodology").json()
    assert body["verification_status"] == "verified"
    assert body["professionally_verified"] is True
    assert body["verification"]["reviewer_name"] == "Dr A. Ecologist"


def test_signoff_endpoint_records_and_validates(sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml", status="verified")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    admin, admin_tok = _mkuser("admin2@example.com", "administrator")
    _, member_tok = _mkuser("member@example.com", "project_manager")
    c = _client()

    # Non-admin cannot record.
    r = c.post(f"/rulebooks/{DEFAULT_ID}/verification",
               headers=_h(member_tok),
               json={"reviewer_name": "Dr A", "verified_at": "2026-01-01",
                     "professional_registration": "IEEM 1",
                     "signoff_ref": "ref", "review_decision": "approved"})
    assert r.status_code == 403

    r = c.post(f"/rulebooks/{DEFAULT_ID}/verification",
               headers=_h(admin_tok),
               json={"reviewer_name": "Dr A. Ecologist",
                     "verified_at": "2026-01-31",
                     "professional_registration": "IEEM reg. 12345",
                     "signoff_ref": "signed-review.pdf",
                     "review_decision": "approved"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verified"] is True
    assert body["rulebook_sha256"] == verification.rulebook_sha256(rb)

    # The persisted sidecar now verifies independently.
    assert verification.is_verified(rb) is True


def test_signoff_endpoint_rejects_unapproved_yaml(sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml",
                   status="pending_ecologist_review")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    _, admin_tok = _mkuser("admin3@example.com", "administrator")
    r = _client().post(
        f"/rulebooks/{DEFAULT_ID}/verification",
        headers=_h(admin_tok),
        json={"reviewer_name": "Dr A", "verified_at": "2026-01-01",
              "professional_registration": "IEEM 1",
              "signoff_ref": "ref", "review_decision": "approved"})
    assert r.status_code == 409


def test_signoff_endpoint_rejects_bad_decision(sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml", status="verified")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    _, admin_tok = _mkuser("admin4@example.com", "administrator")
    r = _client().post(
        f"/rulebooks/{DEFAULT_ID}/verification",
        headers=_h(admin_tok),
        json={"reviewer_name": "Dr A", "verified_at": "2026-01-01",
              "professional_registration": "IEEM 1",
              "signoff_ref": "ref", "review_decision": "lgtm"})
    assert r.status_code == 422
    assert "review_decision" in str(r.json()["detail"])


def test_run_captures_rulebook_snapshot(sandbox, monkeypatch):
    rb = _rulebook(sandbox / "rules.yaml",
                   status="pending_ecologist_review")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    out = asyncio.run(cli.audit(
        "clean", offline=True,
        decide=lambda m: {"decision": "approve", "reviewer": "t",
                          "acknowledge": True}))
    run_id = out["run_id"]
    snapshot = store.get(run_id, "meta", "rulebook_snapshot")
    assert snapshot is not None
    assert snapshot["module_id"] == DEFAULT_ID
    assert snapshot["rulebook"]["meta"]["name"] == "Test rulebook"
    assert snapshot["rulebook_sha256"] == \
        verification.rulebook_sha256(rb)
    assert snapshot["verification"]["verified"] is False
    assert snapshot["verification"]["status"] == "unverified"


def test_rulebook_edit_does_not_rewrite_run_methodology(
        sandbox, monkeypatch):
    from fieldproof import report as report_mod

    rb = _rulebook(sandbox / "rules.yaml",
                   status="pending_ecologist_review")
    monkeypatch.setattr(config, "RULEBOOK", rb)
    out = asyncio.run(cli.audit(
        "clean", offline=True,
        decide=lambda m: {"decision": "approve", "reviewer": "t",
                          "acknowledge": True}))
    run_id = out["run_id"]

    # Edit the deployed rulebook after the audit started.
    edited = yaml.safe_load(rb.read_text())
    edited["meta"]["name"] = "Edited after the fact"
    rb.write_text(yaml.safe_dump(edited))

    data = report_mod.collect_report_data(run_id)
    assert data["rulebook"]["meta"]["name"] == "Test rulebook"
    md = report_mod.render_markdown(data)
    assert "Edited after the fact" not in md
    assert "METHODOLOGY NOT PROFESSIONALLY VERIFIED" in md
    assert data["rulebook_verification"]["status"] == "unverified"


def test_historical_run_without_snapshot_is_not_snapshotted(sandbox):
    from fieldproof import report as report_mod

    store.put("run-old", "meta", "project",
              {"folder": "clean", "name": "old"})
    data = report_mod.collect_report_data("run-old")
    verification_state = data["rulebook_verification"]
    assert verification_state["status"] == "not_snapshotted"
    assert verification_state["verified"] is False
    md = report_mod.render_markdown(data)
    assert "not_snapshotted" in md


def _awaiting_job(internal_run: str, snapshot: dict | None) -> dict:
    job = {"project": "clean", "internal": internal_run,
           "done": threading.Event(), "result": None, "error": None,
           "approval_wait": threading.Event(), "reply": None,
           "approval_lock": threading.Lock(), "created_by": None}
    job["approval_wait"].set()
    if snapshot is not None:
        store.put(internal_run, "meta", "rulebook_snapshot", snapshot)
    api._JOBS["gatejob"] = job
    return job


def test_unverified_rulebook_blocks_approval_when_gate_enabled(
        sandbox, monkeypatch):
    monkeypatch.setattr(
        config, "REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL", True)
    _awaiting_job("run-gate", {
        "module_id": DEFAULT_ID,
        "rulebook": {},
        "rulebook_sha256": "abc",
        "verification": {"verified": False, "status": "unverified",
                         "problems": ["sign-off record missing"]},
    })
    try:
        c = _client()
        r = c.post("/runs/gatejob/approval",
                   json={"decision": "approve", "reviewer": "ecol",
                         "acknowledge": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "RULEBOOK_NOT_VERIFIED"
        # Reject remains available even when the gate is enabled.
        r = c.post("/runs/gatejob/approval",
                   json={"decision": "reject", "reviewer": "ecol",
                         "acknowledge": True})
        assert r.status_code == 200
    finally:
        api._JOBS.pop("gatejob", None)


def test_verified_rulebook_passes_approval_gate(sandbox, monkeypatch):
    monkeypatch.setattr(
        config, "REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL", True)
    _awaiting_job("run-gate-ok", {
        "module_id": DEFAULT_ID,
        "rulebook": {},
        "rulebook_sha256": "abc",
        "verification": {"verified": True, "status": "verified",
                         "problems": []},
    })
    try:
        r = _client().post(
            "/runs/gatejob/approval",
            json={"decision": "approve", "reviewer": "ecol",
                  "acknowledge": True})
        assert r.status_code == 200
    finally:
        api._JOBS.pop("gatejob", None)


def test_missing_snapshot_blocks_approval_when_gate_enabled(
        sandbox, monkeypatch):
    monkeypatch.setattr(
        config, "REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL", True)
    _awaiting_job("run-no-snap", None)
    try:
        r = _client().post(
            "/runs/gatejob/approval",
            json={"decision": "approve", "reviewer": "ecol",
                  "acknowledge": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "RULEBOOK_NOT_VERIFIED"
    finally:
        api._JOBS.pop("gatejob", None)


def test_gate_disabled_allows_unverified_approval(sandbox, monkeypatch):
    monkeypatch.setattr(
        config, "REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL", False)
    _awaiting_job("run-gate-off", {
        "module_id": DEFAULT_ID, "rulebook": {},
        "rulebook_sha256": "abc",
        "verification": {"verified": False, "status": "unverified",
                         "problems": []},
    })
    try:
        r = _client().post(
            "/runs/gatejob/approval",
            json={"decision": "approve", "reviewer": "ecol",
                  "acknowledge": True})
        assert r.status_code == 200
    finally:
        api._JOBS.pop("gatejob", None)
