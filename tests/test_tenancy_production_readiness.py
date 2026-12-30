"""Production tenancy readiness validation (FIELDPROOF_ENFORCE_TENANCY)."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config
from fieldproof.auth import users as auth_users
from fieldproof.tenancy import membership, validation, workspaces


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return tmp_path


def _project(name):
    d = config.PROJECTS / name
    d.mkdir(parents=True, exist_ok=True)
    return name


def _user(email="member@example.com"):
    return auth_users.create_user(
        full_name="Member", email=email,
        password="a-very-long-password-123", role="read_only_auditor")


def test_no_projects_is_ready(env):
    assert validation.validate_tenancy() == []


def test_unassigned_project_is_flagged(env):
    _project("willowmere")
    problems = validation.validate_tenancy()
    assert any("no explicit workspace assignment" in p for p in problems)


def test_project_in_default_workspace_is_flagged(env):
    _project("willowmere")
    workspaces.ensure_default()
    workspaces.assign_project("willowmere", workspaces.DEFAULT_WS)
    problems = validation.validate_tenancy()
    assert any("shared default workspace" in p for p in problems)


def test_workspace_without_active_membership_is_flagged(env):
    _project("willowmere")
    ws = workspaces.create_workspace("Consultancy A", "consultancy-a")
    workspaces.assign_project("willowmere", ws["workspace_id"])
    problems = validation.validate_tenancy()
    assert any("no active memberships" in p for p in problems)


def test_fully_configured_tenancy_passes(env):
    _project("willowmere")
    _project("other-site")
    user = _user()
    ws_a = workspaces.create_workspace("Consultancy A", "consultancy-a")
    ws_b = workspaces.create_workspace("Consultancy B", "consultancy-b")
    workspaces.assign_project("willowmere", ws_a["workspace_id"])
    workspaces.assign_project("other-site", ws_b["workspace_id"])
    membership.set_membership(ws_a["workspace_id"], user["user_id"])
    membership.set_membership(ws_b["workspace_id"], user["user_id"])
    assert validation.validate_tenancy() == []


def test_suspended_membership_does_not_count(env):
    _project("willowmere")
    user = _user()
    ws = workspaces.create_workspace("Consultancy A", "consultancy-a")
    workspaces.assign_project("willowmere", ws["workspace_id"])
    membership.set_membership(ws["workspace_id"], user["user_id"],
                              status="suspended")
    problems = validation.validate_tenancy()
    assert any("no active memberships" in p for p in problems)


def test_membership_for_missing_user_is_flagged(env):
    _project("willowmere")
    ws = workspaces.create_workspace("Consultancy A", "consultancy-a")
    workspaces.assign_project("willowmere", ws["workspace_id"])
    membership.set_membership(ws["workspace_id"], "ghost-user")
    problems = validation.validate_tenancy()
    assert any("missing user" in p for p in problems)


def test_stale_mapping_for_missing_project_is_flagged(env):
    _project("willowmere")
    ws = workspaces.create_workspace("Consultancy A", "consultancy-a")
    user = _user()
    workspaces.assign_project("deleted-project", ws["workspace_id"])
    workspaces.assign_project("willowmere", ws["workspace_id"])
    membership.set_membership(ws["workspace_id"], user["user_id"])
    problems = validation.validate_tenancy()
    assert any("missing project" in p for p in problems)


def test_readyz_includes_tenancy_check_only_when_enforced(env, monkeypatch):
    monkeypatch.setattr(config, "ENFORCE_TENANCY", True)
    _project("willowmere")  # unassigned -> tenancy problem -> 503
    client = TestClient(api.app)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert "tenancy" in r.json()["checks"]
    assert r.json()["checks"]["tenancy"]["ok"] is False


def test_readyz_tenancy_check_passes_when_configured(env, monkeypatch):
    monkeypatch.setattr(config, "ENFORCE_TENANCY", True)
    _project("willowmere")
    user = _user()
    ws = workspaces.create_workspace("Consultancy A", "consultancy-a")
    workspaces.assign_project("willowmere", ws["workspace_id"])
    membership.set_membership(ws["workspace_id"], user["user_id"])
    client = TestClient(api.app)
    r = client.get("/readyz")
    assert r.json()["checks"]["tenancy"]["ok"] is True
