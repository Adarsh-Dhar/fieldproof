"""Self-service registration: /auth/register."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    monkeypatch.setattr(config, "ALLOW_SELF_REGISTRATION", True)
    return TestClient(api.app)


def test_register_creates_read_only_auditor_and_logs_in(client):
    r = client.post("/auth/register", json={
        "full_name": "New Person", "email": "new@example.com",
        "password": "a-very-long-password-123"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["role"] == "read_only_auditor"
    assert body["user"]["credentials_status"] == "unverified"
    assert body["token"]
    # The returned session token resolves to the new user. (/auth/me sits
    # behind _auth, which is only registered when API_KEY is set — resolve
    # the identity directly like the other auth tests do.)
    from fieldproof.auth import authentication as authn
    req = type("R", (), {"headers": {
        "authorization": f"Bearer {body['token']}"}})()
    ident = authn.resolve_identity(req, api_key="")
    assert ident["is_user"] is True
    assert ident["email"] == "new@example.com"
    assert ident["role"] == "read_only_auditor"


def test_register_rejects_duplicate_email(client):
    payload = {"full_name": "New Person", "email": "dup@example.com",
               "password": "a-very-long-password-123"}
    assert client.post("/auth/register", json=payload).status_code == 201
    assert client.post("/auth/register", json=payload).status_code == 409


def test_register_rejects_short_password(client):
    r = client.post("/auth/register", json={
        "full_name": "New Person", "email": "short@example.com",
        "password": "short"})
    assert r.status_code == 422


def test_registered_user_cannot_self_elevate(client):
    """Registration must never mint privileged roles — try role injection."""
    r = client.post("/auth/register", json={
        "full_name": "Sneaky", "email": "sneaky@example.com",
        "password": "a-very-long-password-123",
        "role": "administrator"})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "read_only_auditor"


def test_registration_is_disabled_by_default_when_flag_off(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOW_SELF_REGISTRATION", False)
    r = client.post("/auth/register", json={
        "full_name": "Blocked", "email": "blocked@example.com",
        "password": "a-very-long-password-123"})
    assert r.status_code == 404
