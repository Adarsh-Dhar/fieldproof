"""First-boot account provisioning via FIELDPROOF_BOOTSTRAP_USERS."""
import json

import pytest

from fieldproof import config
from fieldproof.auth import users


@pytest.fixture()
def empty_store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    return tmp_path


def _specs(*entries):
    return json.dumps(list(entries))


def test_bootstrap_creates_accounts_on_empty_store(empty_store, monkeypatch):
    monkeypatch.setenv("FIELDPROOF_BOOTSTRAP_USERS", _specs(
        {"full_name": "Ada Admin", "email": "admin@example.com",
         "password": "a-strong-password-123", "role": "administrator"},
        {"full_name": "Rev Reviewer", "email": "rev@example.com",
         "password": "another-strong-pass", "role": "ecologist_reviewer"}))
    created = users.bootstrap_users_from_env()
    assert {u["email"] for u in created} == {"admin@example.com",
                                            "rev@example.com"}
    assert users.get_user_by_email("admin@example.com")["role"] == \
        "administrator"
    # Credentials actually work.
    assert users.authenticate("admin@example.com",
                              "a-strong-password-123")["role"] == \
        "administrator"


def test_bootstrap_is_noop_once_store_has_users(empty_store, monkeypatch):
    users.create_user(full_name="Existing", email="existing@example.com",
                      password="existing-password-1", role="administrator")
    monkeypatch.setenv("FIELDPROOF_BOOTSTRAP_USERS", _specs(
        {"full_name": "Late", "email": "late@example.com",
         "password": "late-password-1234", "role": "administrator"}))
    assert users.bootstrap_users_from_env() == []
    assert users.get_user_by_email("late@example.com") is None


def test_bootstrap_unset_env_is_noop(empty_store, monkeypatch):
    monkeypatch.delenv("FIELDPROOF_BOOTSTRAP_USERS", raising=False)
    assert users.bootstrap_users_from_env() == []


def test_bootstrap_rejects_malformed_json(empty_store, monkeypatch):
    monkeypatch.setenv("FIELDPROOF_BOOTSTRAP_USERS", "{not json")
    with pytest.raises(json.JSONDecodeError):
        users.bootstrap_users_from_env()


def test_bootstrap_validates_before_creating(empty_store, monkeypatch):
    """A bad entry must fail the whole batch — no partial provisioning."""
    monkeypatch.setenv("FIELDPROOF_BOOTSTRAP_USERS", _specs(
        {"full_name": "Good", "email": "good@example.com",
         "password": "good-password-1234", "role": "administrator"},
        {"full_name": "Bad", "email": "bad@example.com",
         "password": "short", "role": "administrator"}))
    with pytest.raises(ValueError):
        users.bootstrap_users_from_env()
    assert users.get_user_by_email("good@example.com") is None


def test_bootstrap_rejects_unknown_role(empty_store, monkeypatch):
    monkeypatch.setenv("FIELDPROOF_BOOTSTRAP_USERS", _specs(
        {"full_name": "Root", "email": "root@example.com",
         "password": "root-password-1234", "role": "superuser"}))
    with pytest.raises(ValueError):
        users.bootstrap_users_from_env()
