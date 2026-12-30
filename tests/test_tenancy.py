"""Workspace (tenant) isolation tests.

A workspace with no active members is a shared/open workspace, so
existing single-workspace deployments are unaffected. Once an
administrator records memberships the workspace is restricted: members
keep access, non-members get 403 on project/run-scoped paths and the
project disappears from listings. The administrator role and the
service/anonymous identities remain trusted operators.
"""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store
from fieldproof.auth import sessions as auth_sessions
from fieldproof.auth import users as auth_users
from fieldproof.tenancy import workspaces as tenancy_workspaces


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "k" * 40)


def _mkuser(email, role):
    user = auth_users.create_user(
        full_name=email.split("@")[0], email=email,
        password="correct-horse-1234", role=role)
    return user, auth_sessions.create_session(user)["token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _client():
    return TestClient(api.app)


def _project(name):
    d = config.PROJECTS / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text('{"name": "%s"}' % name)
    return name


def _workspace(c, admin_h, name):
    r = c.post("/tenancy/workspaces", headers=admin_h,
               json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["workspace_id"]


def _member(c, admin_h, ws, user_id, role="member"):
    r = c.put("/tenancy/memberships", headers=admin_h,
              json={"workspace_id": ws, "user_id": user_id, "role": role})
    assert r.status_code == 200, r.text


@pytest.fixture()
def orgs():
    c = _client()
    admin, admin_tok = _mkuser("admin@x.com", "administrator")
    user_a, tok_a = _mkuser("a@x.com", "project_manager")
    user_b, tok_b = _mkuser("b@x.com", "project_manager")
    admin_h = _h(admin_tok)
    ws_a = _workspace(c, admin_h, "Org A")
    ws_b = _workspace(c, admin_h, "Org B")
    _member(c, admin_h, ws_a, user_a["user_id"])
    _member(c, admin_h, ws_b, user_b["user_id"])
    proj_a = _project("proj-a")
    proj_b = _project("proj-b")
    r = c.put(f"/tenancy/projects/{proj_a}/workspace", headers=admin_h,
              json={"workspace_id": ws_a})
    assert r.status_code == 200, r.text
    r = c.put(f"/tenancy/projects/{proj_b}/workspace", headers=admin_h,
              json={"workspace_id": ws_b})
    assert r.status_code == 200, r.text
    return {"c": c, "admin_h": admin_h, "tok_a": tok_a, "tok_b": tok_b,
            "user_a": user_a, "user_b": user_b,
            "ws_a": ws_a, "ws_b": ws_b,
            "proj_a": proj_a, "proj_b": proj_b}


def test_non_member_denied_project_and_listings(orgs):
    c = orgs["c"]
    # User B cannot read Org A's project.
    r = c.get(f"/projects/{orgs['proj_a']}", headers=_h(orgs["tok_b"]))
    assert r.status_code == 403
    # Member can.
    r = c.get(f"/projects/{orgs['proj_a']}", headers=_h(orgs["tok_a"]))
    assert r.status_code == 200
    # Listings are scoped.
    projects_b = c.get("/projects", headers=_h(orgs["tok_b"])).json()
    assert orgs["proj_a"] not in projects_b
    assert orgs["proj_b"] in projects_b
    dash = c.get("/dashboard", headers=_h(orgs["tok_b"])).json()
    ids = {p["id"] for p in dash["projects"]}
    assert orgs["proj_a"] not in ids and orgs["proj_b"] in ids


def test_run_scoped_paths_enforce_workspace(orgs):
    c = orgs["c"]
    # Fake a stored run belonging to Org A's project.
    store.put("run-x", "meta", "project", {"folder": orgs["proj_a"]})
    r = c.get("/runs/run-x/findings", headers=_h(orgs["tok_b"]))
    assert r.status_code == 403
    r = c.get("/runs/run-x/findings", headers=_h(orgs["tok_a"]))
    assert r.status_code != 403


def test_open_workspace_stays_accessible():
    """A workspace with zero members is shared — no isolation yet."""
    c = _client()
    _, admin_tok = _mkuser("admin2@x.com", "administrator")
    _, tok_b = _mkuser("b2@x.com", "project_manager")
    admin_h = _h(admin_tok)
    ws = _workspace(c, admin_h, "Open Org")
    proj = _project("open-proj")
    c.put(f"/tenancy/projects/{proj}/workspace", headers=admin_h,
          json={"workspace_id": ws})
    # No memberships recorded → still open.
    r = c.get(f"/projects/{proj}", headers=_h(tok_b))
    assert r.status_code == 200


def test_suspended_membership_denies_access(orgs):
    c = orgs["c"]
    r = c.put("/tenancy/memberships", headers=orgs["admin_h"],
              json={"workspace_id": orgs["ws_a"],
                    "user_id": orgs["user_a"]["user_id"],
                    "status": "suspended"})
    assert r.status_code == 200
    # The suspended member loses access; the workspace stays restricted
    # (it does NOT silently reopen to everyone).
    r = c.get(f"/projects/{orgs['proj_a']}", headers=_h(orgs["tok_a"]))
    assert r.status_code == 403
    r = c.get(f"/projects/{orgs['proj_a']}", headers=_h(orgs["tok_b"]))
    assert r.status_code == 403


def test_admin_bypasses_membership(orgs):
    c = orgs["c"]
    # Administrator is a trusted operator: sees every workspace.
    projects = c.get("/projects", headers=orgs["admin_h"]).json()
    assert orgs["proj_a"] in projects and orgs["proj_b"] in projects
    r = c.get(f"/projects/{orgs['proj_a']}", headers=orgs["admin_h"])
    assert r.status_code == 200


def test_non_admin_cannot_manage_tenancy(orgs):
    c = orgs["c"]
    r = c.get("/tenancy/workspaces", headers=_h(orgs["tok_a"]))
    assert r.status_code == 403
    r = c.put("/tenancy/memberships", headers=_h(orgs["tok_a"]),
              json={"workspace_id": orgs["ws_a"],
                    "user_id": orgs["user_b"]["user_id"]})
    assert r.status_code == 403


def test_tenancy_me_reports_memberships(orgs):
    c = orgs["c"]
    me = c.get("/tenancy/me", headers=_h(orgs["tok_a"])).json()
    assert me["workspaces"] == [
        {"workspace_id": orgs["ws_a"], "role": "member"}]
    assert me["unrestricted"] is False


def test_create_project_lands_in_caller_workspace(orgs):
    c = orgs["c"]
    r = c.post("/projects", headers=_h(orgs["tok_a"]), json={
        "name": "new-proj", "lat": 52.0, "lon": -1.0})
    assert r.status_code == 200, r.text
    assert r.json()["workspace_id"] == orgs["ws_a"]
    # And it is immediately invisible to Org B.
    r = c.get("/projects/new-proj", headers=_h(orgs["tok_b"]))
    assert r.status_code == 403


# ------------------------------------------- service identity + enforcement --

def _svc_headers():
    return {"X-API-Key": "k" * 40}


def test_service_identity_unrestricted_when_enforcement_off(orgs):
    """Default single-workspace deployments: the shared API key keeps
    operating across projects."""
    c = orgs["c"]
    for proj in (orgs["proj_a"], orgs["proj_b"]):
        r = c.get(f"/projects/{proj}", headers=_svc_headers())
        assert r.status_code == 200


def test_service_identity_denied_when_enforcement_on(orgs, monkeypatch):
    """With FIELDPROOF_ENFORCE_TENANCY=1 the shared service key must not
    bypass workspace membership."""
    monkeypatch.setattr(config, "ENFORCE_TENANCY", True)
    c = orgs["c"]
    for proj in (orgs["proj_a"], orgs["proj_b"]):
        r = c.get(f"/projects/{proj}", headers=_svc_headers())
        assert r.status_code == 403
    # Members and administrators are unaffected.
    assert c.get(f"/projects/{orgs['proj_a']}",
                 headers=_h(orgs["tok_a"])).status_code == 200
    assert c.get(f"/projects/{orgs['proj_a']}",
                 headers=orgs["admin_h"]).status_code == 200


def test_cross_workspace_report_evidence_and_links_denied(orgs):
    c = orgs["c"]
    store.put("run-b", "meta", "project", {"folder": orgs["proj_b"]})
    tok_a = _h(orgs["tok_a"])
    # Report, PDF and evidence archive of Org B's run.
    for path in ("/runs/run-b/report", "/runs/run-b/report.pdf",
                 "/runs/run-b/evidence.zip"):
        assert c.get(path, headers=tok_a).status_code == 403, path
    # Biodiversity link filter scoped to Org B's project.
    r = c.get("/biodiversity/links",
              params={"project": orgs["proj_b"]}, headers=tok_a)
    assert r.status_code == 403
    # The run's owner (Org B member) is not blocked by tenancy.
    r = c.get("/runs/run-b/report", headers=_h(orgs["tok_b"]))
    assert r.status_code != 403
    # Administrator reaches both workspaces.
    r = c.get("/runs/run-b/report", headers=orgs["admin_h"])
    assert r.status_code != 403


def test_unassigned_project_fails_production_readiness(
        orgs, monkeypatch):
    monkeypatch.setattr(config, "ENFORCE_TENANCY", True)
    _project("unassigned-proj")
    r = orgs["c"].get("/readyz", headers=orgs["admin_h"])
    assert r.status_code == 503
    checks = r.json()["checks"]
    assert checks["tenancy"]["ok"] is False
    assert "unassigned-proj" in checks["tenancy"]["detail"]
