"""Reliability and security tests: production config, readiness, atomic
job reservation, approvals, backups, evidence-source integrity, and
individual user authentication."""
import io
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    c = TestClient(api.app)
    c.post("/projects", json={"name": "p1", "lat": 52.0, "lon": -1.5})
    return c


# ------------------------------------------------------- production config --

def test_production_config_accepts_valid(monkeypatch):
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "API_KEY", "a" * 40)
    monkeypatch.setattr(config, "TOKEN_SECRET", "b" * 40)
    monkeypatch.setenv("FIELDPROOF_CORS", "https://fieldproof.example.com")
    assert config.validate_production_config() == []


def test_production_config_rejects_missing_secrets(monkeypatch):
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(config, "TOKEN_SECRET", "")
    monkeypatch.setenv("FIELDPROOF_CORS", "https://fieldproof.example.com")
    problems = config.validate_production_config()
    assert problems
    assert any("API_KEY" in p for p in problems)
    assert any("TOKEN_SECRET" in p for p in problems)


def test_production_config_rejects_shared_secret(monkeypatch):
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "API_KEY", "x" * 40)
    monkeypatch.setattr(config, "TOKEN_SECRET", "x" * 40)
    monkeypatch.setenv("FIELDPROOF_CORS", "https://fieldproof.example.com")
    problems = config.validate_production_config()
    assert any("differ" in p for p in problems)


def test_production_config_rejects_wildcard_cors(monkeypatch):
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "API_KEY", "a" * 40)
    monkeypatch.setattr(config, "TOKEN_SECRET", "b" * 40)
    monkeypatch.setenv("FIELDPROOF_CORS", "*")
    problems = config.validate_production_config()
    assert any("CORS" in p or "wildcard" in p.lower() for p in problems)


def test_development_config_never_blocks(monkeypatch):
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(config, "TOKEN_SECRET", "")
    assert config.validate_production_config() == []


# ------------------------------------------------------------- readiness ----

def test_readyz_ok(client):
    r = client.get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True
    assert body["checks"]["database"]["ok"] is True


def test_readyz_fails_when_db_unavailable(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db gone")
    monkeypatch.setattr(store, "put", boom)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["ready"] is False
    assert r.json()["checks"]["database"]["ok"] is False


# --------------------------------------------------- atomic job reservation --

def test_active_job_claim_is_atomic(client):
    """Only one reservation per project, even under threads."""
    results = []

    def claim(i):
        results.append(store.claim_active_job("p1", f"job{i}"))

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(results) == 1


def test_second_audit_rejected_while_job_live(client):
    """A live in-memory job blocks a second start for the same project."""
    import threading as _t
    job = {"project": "p1", "internal": None, "done": _t.Event(),
           "result": None, "error": None,
           "approval_wait": _t.Event(), "reply": None}
    api._JOBS["livejob1"] = job
    try:
        r = client.post("/projects/p1/runs", params={"offline": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "AUDIT_ALREADY_RUNNING"
    finally:
        job["done"].set()
        api._JOBS.pop("livejob1", None)


def test_idempotency_key_returns_same_run(client, monkeypatch):
    """Repeating a start request with the same Idempotency-Key does not
    launch a second audit."""
    calls = []

    def fake_start(project, offline, model=None,
                   acknowledged_manifest_sha256=None, actor=None):
        calls.append(project)
        return "fake-run-id"

    monkeypatch.setattr(api, "_start_audit", fake_start)
    r1 = client.post("/projects/p1/runs", params={"offline": True},
                     headers={"Idempotency-Key": "abc123"})
    r2 = client.post("/projects/p1/runs", params={"offline": True},
                     headers={"Idempotency-Key": "abc123"})
    assert r1.json() == r2.json() == {"run_id": "fake-run-id"}
    assert len(calls) == 1


# ------------------------------------------------------------- approvals ----

def test_duplicate_approval_rejected(client):
    """A second approval submission for the same run is refused."""
    import threading as _t
    job = {"project": "p1", "internal": "int1", "done": _t.Event(),
           "result": None, "error": None,
           "approval_wait": _t.Event(), "reply": None,
           "approval_lock": _t.Lock()}
    job["approval_wait"].set()
    api._JOBS["apprjob"] = job
    try:
        body = {"decision": "approve", "reviewer": "ecologist",
                "acknowledge": True}
        r1 = client.post("/runs/apprjob/approval", json=body)
        assert r1.status_code == 200
        r2 = client.post("/runs/apprjob/approval", json=body)
        assert r2.status_code == 409
    finally:
        api._JOBS.pop("apprjob", None)


def test_concurrent_approvals_only_one_wins(client):
    import threading as _t
    job = {"project": "p1", "internal": "int2", "done": _t.Event(),
           "result": None, "error": None,
           "approval_wait": _t.Event(), "reply": None,
           "approval_lock": _t.Lock()}
    job["approval_wait"].set()
    api._JOBS["apprjob2"] = job
    codes = []

    def submit():
        r = client.post("/runs/apprjob2/approval",
                        json={"decision": "approve", "reviewer": "ecologist",
                              "acknowledge": True})
        codes.append(r.status_code)

    try:
        ts = [threading.Thread(target=submit) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert sorted(codes) == [200, 409, 409, 409]
    finally:
        api._JOBS.pop("apprjob2", None)


# ------------------------------------------------------------- backup --------

def test_backup_and_restore_roundtrip(client, tmp_path):
    store.put("runx", "finding", "F-1", {"id": "F-1", "message": "test"})
    backup_dir = tmp_path / "backups"
    result = store.backup_all(backup_dir)
    assert Path(result["backup_dir"]).is_dir()
    db_copy = Path(result["backup_dir"]) / "fieldproof.db"
    assert db_copy.is_file()
    # Restore into a fresh path and verify the document survives.
    restored = tmp_path / "restored" / "fieldproof.db"
    store.restore_db(db_copy, restored)
    import sqlite3
    conn = sqlite3.connect(str(restored))
    try:
        row = conn.execute(
            "SELECT body FROM doc WHERE run='runx' AND kind='finding'"
            " AND id='F-1'").fetchone()
    finally:
        conn.close()
    assert row is not None
    assert json.loads(row[0])["message"] == "test"


def test_quick_check_passes(client):
    assert store.quick_check() is True


# ------------------------------------------------------- evidence source ----

def _fake_snapshot(client, monkeypatch):
    """Plant a minimal evidence snapshot + manifest for run 'snaprun'."""
    snap_dir = config.OUTPUT / "snapshots" / "snaprun"
    snap_dir.mkdir(parents=True, exist_ok=True)
    payload = b"obs_id,species\nOBS-1,pipistrelle\n"
    (snap_dir / "observations.csv").write_bytes(payload)
    import hashlib
    sha = hashlib.sha256(payload).hexdigest()
    store.put("snaprun", "meta", "project", {"folder": "p1"})
    store.put("snaprun", "meta", "evidence_snapshot",
              {"relative_dir": "snapshots/snaprun",
               "manifest_sha256": "m"})
    store.put("snaprun", "meta", "evidence_manifest",
              {"manifest_sha256": "m",
               "files": {"observations.csv": {"sha256": sha,
                                              "bytes": len(payload)}}})
    return snap_dir


def test_source_file_serves_verified_snapshot(client):
    _fake_snapshot(client, None)
    r = client.get("/runs/snaprun/source/observations.csv")
    assert r.status_code == 200
    assert r.content.startswith(b"obs_id")
    assert r.headers["x-fieldproof-integrity"] == "verified"
    assert r.headers["x-fieldproof-run-id"] == "snaprun"


def test_source_file_rejects_traversal(client):
    _fake_snapshot(client, None)
    r = client.get("/runs/snaprun/source/..%2F..%2Fsecret.txt")
    assert r.status_code in (400, 404)


def test_source_file_404_when_not_in_manifest(client):
    snap_dir = _fake_snapshot(client, None)
    (snap_dir / "extra.txt").write_text("not in manifest")
    r = client.get("/runs/snaprun/source/extra.txt")
    assert r.status_code == 404


def test_source_file_409_on_corruption(client):
    snap_dir = _fake_snapshot(client, None)
    (snap_dir / "observations.csv").write_bytes(b"tampered")
    r = client.get("/runs/snaprun/source/observations.csv")
    assert r.status_code == 409


def test_source_csv_row_preview(client):
    _fake_snapshot(client, None)
    r = client.get("/runs/snaprun/source/observations.csv", params={"row": 2})
    assert r.status_code == 200
    body = r.json()
    assert body["fields"]["species"] == "pipistrelle"


# --------------------------------------------------------- user accounts -----

def test_user_login_session_flow(client):
    from fieldproof.auth import users, sessions
    admin = users.create_user(full_name="Admin", email="admin@x.com",
                              password="correct-horse-1", role="administrator")
    # create_user writes to the real store path — fine under tmp OUTPUT.
    sess = sessions.create_session(admin)
    r = client.get("/auth/me",
                   headers={"Authorization": f"Bearer {sess['token']}"})
    # /auth/me is behind _auth only when API_KEY set; with API_KEY="" the
    # dependency is not registered, so identity won't resolve — call the
    # resolver directly instead.
    from fieldproof.auth import authentication as authn
    class _Req:
        headers = {"authorization": f"Bearer {sess['token']}"}
        class state:
            identity = None
        url = type("U", (), {"path": "/x"})()
    ident = authn.resolve_identity(_Req(), api_key="")
    assert ident["user_id"] == admin["user_id"]
    assert ident["is_user"] is True
    assert "users.manage" in ident["permissions"]


def test_user_permissions_matrix():
    from fieldproof.auth import permissions as perms
    assert "audits.approve" in perms.permissions_for("ecologist_reviewer")
    assert "audits.approve" not in perms.permissions_for("read_only_auditor")
    assert "users.manage" in perms.permissions_for("administrator")
    assert "users.manage" not in perms.permissions_for("project_manager")


def test_credential_gating():
    from fieldproof.auth import permissions as perms
    user = {"role": "ecologist_reviewer",
            "credentials_status": "unverified"}
    assert not perms.credential_allows(user, "findings.review")
    user["credentials_status"] = "verified"
    assert perms.credential_allows(user, "findings.review")


def test_review_uses_session_identity(client):
    """An authenticated user's review records THEIR identity, ignoring any
    reviewer name in the request body."""
    from fieldproof.auth import users, sessions, authentication as authn
    reviewer = users.create_user(full_name="Real Reviewer",
                                 email="rev@x.com",
                                 password="correct-horse-1",
                                 role="ecologist_reviewer")
    users.set_credentials_status(reviewer["user_id"], "verified",
                                 verified_by="admin")
    sess = sessions.create_session(reviewer)
    ident = authn.resolve_identity(
        type("R", (), {"headers": {"authorization":
                                   f"Bearer {sess['token']}"}})(),
        api_key="")
    assert ident["is_user"] is True
    assert ident["full_name"] == "Real Reviewer"
    # _actor_fields must return the session identity, not the body's name.
    class _Req:
        state = type("S", (), {"identity": ident})()
    body = type("B", (), {"reviewer": "Impostor Name",
                          "declared_role": "admin"})()
    fields = api._actor_fields(_Req(), body.reviewer, body.declared_role)
    assert fields["reviewer"] == "Real Reviewer"
    assert fields["actor_id"] == reviewer["user_id"]
    assert fields["actor_role"] == "ecologist_reviewer"
    assert fields["credentials_status"] == "verified"


def test_review_falls_back_to_submitted_name_when_anonymous():
    class _Req:
        state = type("S", (), {"identity": None})()
    fields = api._actor_fields(_Req(), "Sam Ecologist", "senior")
    assert fields["reviewer"] == "Sam Ecologist"
    assert fields["actor_id"] == "anonymous"
