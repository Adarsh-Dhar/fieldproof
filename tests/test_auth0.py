"""Auth0 SSO identity resolution and external account linking."""
import pytest
from fastapi import HTTPException

from fieldproof import config
from fieldproof.auth import auth0, users


@pytest.fixture()
def auth0_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(config, "AUTH0_DOMAIN", "tenant.us.auth0.com")
    monkeypatch.setattr(config, "AUTH0_AUDIENCE", "https://fieldproof-api")
    monkeypatch.setattr(config, "AUTH0_CLIENT_ID", "spa-client-id")
    monkeypatch.setattr(config, "AUTH0_ENABLED", True)
    config.OUTPUT.mkdir(parents=True, exist_ok=True)

    claims = {
        "sub": "auth0|abc123",
        "email": "person@example.com",
        "name": "Test Person",
        "iss": "https://tenant.us.auth0.com/",
        "aud": "https://fieldproof-api",
        "exp": 9999999999,
        "email_verified": True,
    }

    class _Key:
        key = "fake-key"

    class _JWKS:
        def get_signing_key_from_jwt(self, token):
            return _Key()

    monkeypatch.setattr(auth0, "_client", lambda: _JWKS())
    monkeypatch.setattr(auth0.jwt, "decode",
                        lambda *a, **k: dict(claims))
    return claims


def _resolve(token="jwt.token.here"):
    return auth0.resolve_auth0_identity(token)


def test_unverified_auth0_email_is_rejected(auth0_env):
    auth0_env["email_verified"] = False
    with pytest.raises(HTTPException) as exc:
        _resolve()
    assert exc.value.status_code == 401


def test_namespaced_email_verified_claim_also_accepted(auth0_env):
    auth0_env.pop("email_verified")
    auth0_env["https://fieldproof/email_verified"] = True
    ident = _resolve()
    assert ident["email"] == "person@example.com"


def test_namespaced_email_claim_accepted(auth0_env):
    auth0_env.pop("email")
    auth0_env["https://fieldproof/email"] = "person@example.com"
    ident = _resolve()
    assert ident["email"] == "person@example.com"


def test_namespaced_name_claim_used(auth0_env):
    auth0_env.pop("name")
    auth0_env["https://fieldproof/name"] = "Namespaced Person"
    ident = _resolve()
    assert ident["full_name"] == "Namespaced Person"


def test_missing_email_rejected(auth0_env):
    auth0_env.pop("email")
    with pytest.raises(HTTPException) as exc:
        _resolve()
    assert exc.value.status_code == 401


def test_unverified_auth0_cannot_take_over_local_account(auth0_env):
    local = users.create_user(
        full_name="Local Person", email="person@example.com",
        password="a-very-long-password-123", role="administrator")
    auth0_env["email_verified"] = False
    auth0_env["https://fieldproof/email_verified"] = False
    with pytest.raises(HTTPException) as exc:
        _resolve()
    assert exc.value.status_code == 401
    again = users.get_user(local["user_id"])
    assert again.get("external_sub") in (None, "")
    assert again["role"] == "administrator"


def test_verified_email_links_existing_local_account(auth0_env):
    local = users.create_user(
        full_name="Local Person", email="person@example.com",
        password="a-very-long-password-123", role="project_manager")
    ident = _resolve()
    assert ident["user_id"] == local["user_id"]
    assert ident["role"] == "project_manager"
    assert users.get_user(local["user_id"]).get("external_sub") == "auth0|abc123"


def test_different_subject_cannot_link_without_verified_email(auth0_env):
    """allow_email_link=False must not match OR shadow an email account."""
    local = users.create_user(
        full_name="Local Person", email="person@example.com",
        password="a-very-long-password-123", role="administrator")
    with pytest.raises(ValueError, match="already exists"):
        users.upsert_external_user(
            external_sub="auth0|other", email="person@example.com",
            full_name="Other", role="read_only_auditor",
            allow_email_link=False)
    # The local account is untouched and still password-authenticable.
    again = users.get_user(local["user_id"])
    assert again["role"] == "administrator"
    assert again.get("external_sub") in (None, "")


def test_auth0_role_claim_cannot_create_administrator(auth0_env):
    ident = _resolve()
    assert ident["role"] == "read_only_auditor"
    stored = users.get_user(ident["user_id"])
    assert stored["role"] == "read_only_auditor"


def test_suspended_fieldproof_user_remains_blocked(auth0_env):
    ident = _resolve()
    users.update_user(ident["user_id"], status="suspended")
    with pytest.raises(HTTPException) as exc:
        _resolve()
    assert exc.value.status_code == 401


def test_new_external_user_is_read_only_even_if_role_requested(
        tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    user = users.upsert_external_user(
        external_sub="auth0|new", email="new@example.com",
        full_name="New", role="administrator")
    assert user["role"] == "read_only_auditor"
