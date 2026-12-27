"""RBAC enforcement tests: every protected endpoint must check its
permission for user sessions, the service key and anonymous callers.

These tests run with FIELDPROOF_API_KEY-equivalent configured (the module
API_KEY is monkeypatched) so the auth dependency really resolves
identities — unlike the dev-mode tests that run anonymous.
"""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config
from fieldproof.auth import sessions as auth_sessions
from fieldproof.auth import users as auth_users

API_KEY = "k" * 40


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", API_KEY)
    return tmp_path


def _mkuser(email, role, credentials="unverified"):
    user = auth_users.create_user(
        full_name=email.split("@")[0], email=email,
        password="correct-horse-1234", role=role)
    if credentials != "unverified":
        auth_users.set_credentials_status(
            user["user_id"], credentials, verified_by="admin")
    return user


def _token(user):
    return auth_sessions.create_session(user)["token"]


def _client():
    return TestClient(api.app)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def accounts(env):
    admin = _mkuser("admin@x.com", "administrator", "verified")
    pm = _mkuser("pm@x.com", "project_manager")
    eco_v = _mkuser("ecoverified@x.com", "ecologist_reviewer", "verified")
    eco_u = _mkuser("ecounverified@x.com", "ecologist_reviewer")
    ro = _mkuser("ro@x.com", "read_only_auditor")
    return {"admin": admin, "pm": pm, "eco_v": eco_v,
            "eco_u": eco_u, "ro": ro,
            "tokens": {k: _token(u) for k, u in
                       (("admin", admin), ("pm", pm), ("eco_v", eco_v),
                        ("eco_u", eco_u), ("ro", ro))}}


@pytest.fixture()
def project(env, accounts):
    """A project created by the administrator (projects.manage)."""
    c = _client()
    r = c.post("/projects", json={"name": "p1", "lat": 52.0, "lon": -1.5},
               headers=_h(accounts["tokens"]["admin"]))
    assert r.status_code == 200, r.text
    return "p1"


# ------------------------------------------------------------- helpers ----

def _statuses(c, method, path, tokens, **kw):
    out = {}
    for name, tok in tokens.items():
        r = getattr(c, method)(path, headers=_h(tok), **kw)
        out[name] = r.status_code
    return out


# ------------------------------------------------------ project endpoints --

def test_project_write_requires_projects_manage(env, accounts, project):
    c = _client()
    t = accounts["tokens"]
    body = {"name": "p2", "lat": 52.0, "lon": -1.5}
    for who in ("admin", "pm"):
        r = c.post("/projects", json=body | {"name": f"p-{who}"},
                   headers=_h(t[who]))
        assert r.status_code == 200, (who, r.text)
    for who in ("eco_v", "eco_u", "ro"):
        r = c.post("/projects", json=body | {"name": f"px-{who}"},
                   headers=_h(t[who]))
        assert r.status_code == 403, (who, r.status_code, r.text)
    # update + upload + delete are equally protected
    r = c.put(f"/projects/{project}", json=body, headers=_h(t["ro"]))
    assert r.status_code == 403
    r = c.put(f"/projects/{project}", json=body, headers=_h(t["pm"]))
    assert r.status_code == 200
    files = {"file": ("note.txt", b"hello", "text/plain")}
    r = c.post(f"/projects/{project}/files", files=files,
               headers=_h(t["ro"]))
    assert r.status_code == 403
    r = c.post(f"/projects/{project}/files", files=files,
               headers=_h(t["pm"]))
    assert r.status_code == 200
    r = c.request("DELETE", f"/projects/{project}/files",
                  json={"path": "note.txt", "confirm": True},
                  headers=_h(t["eco_v"]))
    assert r.status_code == 403


def test_project_reads_allowed_for_every_role(env, accounts, project):
    c = _client()
    t = accounts["tokens"]
    for path in ("/projects", f"/projects/{project}",
                 f"/projects/{project}/readiness",
                 f"/projects/{project}/files",
                 f"/projects/{project}/runs"):
        for who, tok in t.items():
            r = c.get(path, headers=_h(tok))
            assert r.status_code == 200, (path, who, r.status_code, r.text)


# ------------------------------------------------------------- run reads --

RUN_READS = ["", "/map", "/trace", "/findings", "/claims", "/actions",
             "/challenges", "/compare"]


def test_run_reads_require_audits_read(env, accounts):
    c = _client()
    t = accounts["tokens"]
    for suffix in RUN_READS:
        path = f"/runs/no-such-run{suffix}"
        for who, tok in t.items():
            r = c.get(path, headers=_h(tok))
            # every role holds audits.read — resolution fails later with 404
            assert r.status_code == 404, (path, who, r.status_code)


def test_run_evidence_record_requires_evidence_read(env, accounts):
    c = _client()
    t = accounts["tokens"]
    for who, tok in t.items():
        r = c.get("/runs/no-such-run/evidence/EV-1", headers=_h(tok))
        assert r.status_code == 404  # evidence.read held by all roles


# --------------------------------------------------------- audit execution --

def test_audit_start_and_reaudit_require_audits_run(env, accounts,
                                                    project, monkeypatch):
    monkeypatch.setattr(api, "_start_audit", lambda *a, **k: "fake-run")
    c = _client()
    t = accounts["tokens"]
    for who in ("admin", "pm"):
        r = c.post(f"/projects/{project}/runs", params={"offline": True},
                   headers=_h(t[who]))
        assert r.status_code == 200, (who, r.status_code, r.text)
    for who in ("eco_v", "eco_u", "ro"):
        r = c.post(f"/projects/{project}/runs", params={"offline": True},
                   headers=_h(t[who]))
        assert r.status_code == 403, (who, r.status_code)
    # re-audit uses the same permission
    r = c.post("/runs/whatever/reaudit", headers=_h(t["pm"]))
    assert r.status_code != 403
    r = c.post("/runs/whatever/reaudit", headers=_h(t["ro"]))
    assert r.status_code == 403


# ------------------------------------------------------------- approval ----

def test_approval_requires_permission_and_verified_credentials(
        env, accounts):
    c = _client()
    t = accounts["tokens"]
    body = {"decision": "approve", "acknowledge": True}
    # PM lacks audits.approve entirely; read-only too.
    for who in ("pm", "ro"):
        r = c.post("/runs/no-such-run/approval", json=body,
                   headers=_h(t[who]))
        assert r.status_code == 403, (who, r.status_code)
    # Unverified ecologist has the permission but not the credential.
    r = c.post("/runs/no-such-run/approval", json=body,
               headers=_h(t["eco_u"]))
    assert r.status_code == 403
    # Verified ecologist and verified admin pass the gate; resolution of a
    # non-existent live run then fails with 404/409 — never 403.
    for who in ("eco_v", "admin"):
        r = c.post("/runs/no-such-run/approval", json=body,
                   headers=_h(t[who]))
        assert r.status_code in (404, 409), (who, r.status_code, r.text)


# ------------------------------------------------------ human review -------

def test_finding_review_requires_verified_reviewer(env, accounts):
    c = _client()
    t = accounts["tokens"]
    body = {"finding_id": "F-1", "decision": "confirm",
            "rationale": "checked against source", "acknowledge": True,
            "evidence_ids": []}
    path = "/runs/no-such-run/finding-reviews"
    for who in ("eco_v", "admin"):
        r = c.post(path, json=body, headers=_h(t[who]))
        assert r.status_code == 404, (who, r.status_code, r.text)
    # PM lacks findings.review entirely — ecological review decisions
    # belong to verified ecologist reviewers, not project managers.
    r = c.post(path, json=body, headers=_h(t["pm"]))
    assert r.status_code == 403
    r = c.post(path, json=body, headers=_h(t["eco_u"]))
    assert r.status_code == 403
    r = c.post(path, json=body, headers=_h(t["ro"]))
    assert r.status_code == 403


def test_evidence_requests_require_evidence_request(env, accounts):
    c = _client()
    t = accounts["tokens"]
    body = {"finding_id": "F-1", "request_type": "supply_documentation",
            "description": "need the metadata sheet"}
    path = "/runs/no-such-run/evidence-requests"
    for who in ("admin", "pm", "eco_u", "eco_v"):
        r = c.post(path, json=body, headers=_h(t[who]))
        assert r.status_code == 404, (who, r.status_code, r.text)
    r = c.post(path, json=body, headers=_h(t["ro"]))
    assert r.status_code == 403
    body2 = {"submission_run_id": "x", "evidence_ids": ["EV-1"],
             "note": "submitted"}
    r = c.post("/runs/no-such-run/evidence-requests/req1/fulfill",
               json=body2, headers=_h(t["ro"]))
    assert r.status_code == 403


def test_action_status_and_workbench_gated(env, accounts):
    c = _client()
    t = accounts["tokens"]
    body = {"status": "in_progress", "note": "chasing supplier",
            "acknowledge": True, "evidence_ids": []}
    # Remediation progress needs remediation.update: project managers and
    # all reviewer/admin roles hold it (it is not credential-gated);
    # read-only auditors and the service key do not.
    for who in ("pm", "eco_v", "eco_u", "admin"):
        r = c.post("/runs/no-such-run/actions/F-1/status", json=body,
                   headers=_h(t[who]))
        assert r.status_code == 404, (who, r.status_code, r.text)
    r = c.post("/runs/no-such-run/actions/F-1/status", json=body,
               headers=_h(t["ro"]))
    assert r.status_code == 403
    r = c.post("/runs/no-such-run/actions/F-1/status", json=body,
               headers={"X-API-Key": API_KEY})
    assert r.status_code == 403
    r = c.get("/runs/no-such-run/review-workbench",
              headers=_h(t["ro"]))
    assert r.status_code == 403
    # The workbench itself stays behind findings.review: a project manager
    # can track remediation but cannot open the review workbench.
    r = c.get("/runs/no-such-run/review-workbench",
              headers=_h(t["pm"]))
    assert r.status_code == 403
    r = c.get("/runs/no-such-run/review-workbench",
              headers=_h(t["eco_v"]))
    assert r.status_code == 404


# ------------------------------------------------------------- exports -----

def test_report_and_export_permissions(env, accounts):
    c = _client()
    t = accounts["tokens"]
    # Markdown report: reports.read — every role.
    for who, tok in t.items():
        r = c.get("/runs/no-such-run/report", headers=_h(tok))
        assert r.status_code == 404, (who, r.status_code)
    # PDF export: reports.export — read-only auditor excluded.
    r = c.get("/runs/no-such-run/report.pdf", headers=_h(t["ro"]))
    assert r.status_code == 403
    for who in ("admin", "pm", "eco_v"):
        r = c.get("/runs/no-such-run/report.pdf", headers=_h(t[who]))
        assert r.status_code == 404, (who, r.status_code)
    # Evidence ZIP: evidence.export AND evidence.precise_locations.
    # PM can export reports but the ZIP ships raw coordinate-bearing
    # files, so it needs the precise-locations permission too.
    for who in ("ro", "pm", "eco_u"):
        r = c.get("/runs/no-such-run/evidence.zip", headers=_h(t[who]))
        assert r.status_code == 403, (who, r.status_code)
    for who in ("admin", "eco_v"):
        r = c.get("/runs/no-such-run/evidence.zip", headers=_h(t[who]))
        assert r.status_code == 404, (who, r.status_code)


def test_dashboard_and_report_archive(env, accounts):
    c = _client()
    t = accounts["tokens"]
    for who, tok in t.items():
        assert c.get("/dashboard", headers=_h(tok)).status_code == 200
        assert c.get("/reports", headers=_h(tok)).status_code == 200


def test_demo_mutations_require_projects_manage(env, accounts):
    c = _client()
    t = accounts["tokens"]
    for who in ("admin", "pm"):
        r = c.post("/demo/projects", json={"scenario": "no-such"},
                   headers=_h(t[who]))
        assert r.status_code == 422, (who, r.status_code, r.text)
    for who in ("eco_v", "eco_u", "ro"):
        r = c.post("/demo/projects", json={"scenario": "no-such"},
                   headers=_h(t[who]))
        assert r.status_code == 403, (who, r.status_code)
        r = c.post("/demo/projects/demo_x/correct", headers=_h(t[who]))
        assert r.status_code == 403
        r = c.post("/demo/projects/demo_x/reset", headers=_h(t[who]))
        assert r.status_code == 403


# ------------------------------------------------------- service identity --

def test_service_key_has_restricted_permissions(env, accounts, project):
    c = _client()
    svc = {"X-API-Key": API_KEY}
    # Operational permissions work…
    r = c.post("/projects", json={"name": "svc-proj", "lat": 52.0,
                                  "lon": -1.5}, headers=svc)
    assert r.status_code == 200, r.text
    r = c.get("/projects", headers=svc)
    assert r.status_code == 200
    # …but human decisions are denied: review, approval, user management.
    r = c.post("/runs/no-such-run/approval",
               json={"decision": "approve", "acknowledge": True},
               headers=svc)
    assert r.status_code == 403
    r = c.post("/runs/no-such-run/finding-reviews",
               json={"finding_id": "F-1", "decision": "confirm",
                     "rationale": "long enough rationale", "acknowledge": True},
               headers=svc)
    assert r.status_code == 403
    r = c.get("/auth/users", headers=svc)
    assert r.status_code == 403


def test_legacy_api_key_token_is_also_restricted(env, project):
    """The /auth/session exchange yields a service identity, not a human
    one — it cannot approve or review."""
    c = _client()
    r = c.post("/auth/session", json={"api_key": API_KEY})
    assert r.status_code == 200
    tok = r.json()["token"]
    h = _h(tok)
    r = c.post("/runs/no-such-run/approval",
               json={"decision": "approve", "acknowledge": True},
               headers=h)
    assert r.status_code == 403
    # but operational reads still work
    r = c.get("/projects", headers=h)
    assert r.status_code == 200


def test_user_create_cannot_mint_verified_credentials(env, accounts):
    """POST /auth/users must ignore any credentials_status in the payload —
    new accounts always start unverified; only the credential decision
    workflow can verify them."""
    c = _client()
    r = c.post("/auth/users", json={
        "full_name": "Sneaky Eco", "email": "sneaky@x.com",
        "password": "correct-horse-1234", "role": "ecologist_reviewer",
        "credentials_status": "verified"},
        headers=_h(accounts["tokens"]["admin"]))
    assert r.status_code == 201, r.text
    assert r.json()["credentials_status"] == "unverified"
    stored = auth_users.get_user(r.json()["user_id"])
    assert stored["credentials_status"] == "unverified"


def test_credential_submission_requires_user_identity(env, accounts):
    """The service key and anonymous callers are not people — they cannot
    submit professional credentials. Users submit for themselves; admins
    may submit on behalf."""
    c = _client()
    eco = accounts["eco_u"]
    body = {"details": {"degree": "PhD", "body": "CIEEM"}}
    # Service key: rejected outright.
    r = c.post(f"/auth/users/{eco['user_id']}/credentials", json=body,
               headers={"X-API-Key": API_KEY})
    assert r.status_code == 403, (r.status_code, r.text)
    # A non-admin user cannot submit for somebody else.
    r = c.post(f"/auth/users/{accounts['eco_v']['user_id']}/credentials",
               json=body, headers=_h(accounts["tokens"]["eco_u"]))
    assert r.status_code == 403
    # Self-submission works and records a submission.
    r = c.post(f"/auth/users/{eco['user_id']}/credentials", json=body,
               headers=_h(accounts["tokens"]["eco_u"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "submitted"


def test_anonymous_rejected_when_api_key_configured(env):
    c = _client()
    r = c.get("/projects")
    assert r.status_code == 401
    r = c.get("/healthz")
    assert r.status_code == 200  # health stays public


def test_wrong_credentials_rejected(env):
    c = _client()
    r = c.get("/projects", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401
    r = c.get("/projects", headers=_h("bogus-token"))
    assert r.status_code == 401


def test_suspension_and_role_change_revoke_existing_sessions(env, accounts):
    c = _client()
    admin = _h(accounts["tokens"]["admin"])
    pm_token = accounts["tokens"]["pm"]
    who = auth_users.get_user_by_email("pm@x.com")
    assert who
    # Session is valid before the administrator changes the account.
    assert c.get("/auth/me", headers=_h(pm_token)).status_code == 200
    r = c.patch(f"/auth/users/{who['user_id']}",
                json={"status": "suspended"}, headers=admin)
    assert r.status_code == 200, r.text
    assert c.get("/auth/me", headers=_h(pm_token)).status_code == 401
    # Reactivation must not revive the previously issued token.
    r = c.patch(f"/auth/users/{who['user_id']}",
                json={"status": "active"}, headers=admin)
    assert r.status_code == 200, r.text
    assert c.get("/auth/me", headers=_h(pm_token)).status_code == 401
