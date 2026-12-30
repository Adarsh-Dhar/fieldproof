"""Rulebook professional-verification guard."""
from pathlib import Path

import pytest
import yaml

from fieldproof import config
from fieldproof.auth import users as auth_users
from fieldproof.surveys import verification


def _rulebook(tmp_path: Path, status: str = "pending_ecologist_review") \
        -> Path:
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump({
        "meta": {
            "name": "Test rulebook",
            "verification_status": status,
            "verified_by": None,
            "verified_at": None,
        },
        "rules": [],
    }))
    return path


def _signoff(path: Path, recorded_by: str, **overrides) -> dict:
    record = {
        "reviewer_name": "Dr A. Ecologist",
        "professional_registration": "IEEM reg. 12345",
        "verified_at": "2026-01-31",
        "rulebook_sha256": verification.rulebook_sha256(path),
        "signoff_ref": "signed-review.pdf archived 2026-02-01",
        "recorded_by": recorded_by,
        "review_decision": "approved",
    }
    record.update(overrides)
    return record


def _write_signoff(path: Path, record: dict) -> None:
    verification.write_signoff(path, record)


@pytest.fixture()
def store_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(config, "RULEBOOK_SIGNOFF_DIR",
                        tmp_path / "rulebook_signoffs")
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_pending_rulebook_is_not_verified(store_env):
    path = _rulebook(store_env)
    problems = verification.verification_problems(path)
    assert any("pending_ecologist_review" in p for p in problems)
    assert verification.is_verified(path) is False


def test_missing_signoff_is_flagged(store_env):
    path = _rulebook(store_env, status="verified")
    problems = verification.verification_problems(path)
    assert any("sign-off record missing" in p for p in problems)


def test_complete_signoff_verifies(store_env):
    admin = auth_users.create_user(
        full_name="Admin", email="admin@example.com",
        password="a-very-long-password-123", role="administrator")
    path = _rulebook(store_env, status="verified")
    _write_signoff(path, _signoff(path, admin["user_id"]))
    assert verification.verification_problems(path) == []
    assert verification.is_verified(path) is True


def test_rulebook_edit_invalidates_signoff(store_env):
    admin = auth_users.create_user(
        full_name="Admin", email="admin@example.com",
        password="a-very-long-password-123", role="administrator")
    path = _rulebook(store_env, status="verified")
    _write_signoff(path, _signoff(path, admin["user_id"]))
    # Edit the rulebook after sign-off — hash no longer matches.
    path.write_text(path.read_text() + "\n# post-review edit\n")
    problems = verification.verification_problems(path)
    assert any("sha256" in p for p in problems)
    assert verification.is_verified(path) is False


def test_non_admin_cannot_record_verification(store_env):
    user = auth_users.create_user(
        full_name="Ecologist", email="ecol@example.com",
        password="a-very-long-password-123", role="ecologist_reviewer")
    path = _rulebook(store_env, status="verified")
    _write_signoff(path, _signoff(path, user["user_id"]))
    problems = verification.verification_problems(path)
    assert any("administrator" in p for p in problems)


def test_missing_reviewer_fields_are_flagged(store_env):
    admin = auth_users.create_user(
        full_name="Admin", email="admin@example.com",
        password="a-very-long-password-123", role="administrator")
    path = _rulebook(store_env, status="verified")
    record = _signoff(path, admin["user_id"],
                      professional_registration="",
                      signoff_ref="")
    _write_signoff(path, record)
    problems = verification.verification_problems(path)
    assert any("professional_registration" in p for p in problems)
    assert any("signoff_ref" in p for p in problems)


def test_invalid_review_decision_is_flagged(store_env):
    admin = auth_users.create_user(
        full_name="Admin", email="admin@example.com",
        password="a-very-long-password-123", role="administrator")
    path = _rulebook(store_env, status="verified")
    _write_signoff(path, _signoff(path, admin["user_id"],
                                  review_decision="looks-good"))
    problems = verification.verification_problems(path)
    assert any("review_decision" in p for p in problems)


def test_explicit_record_parameter(store_env):
    path = _rulebook(store_env, status="verified")
    record = _signoff(path, "some-admin")
    problems = verification.verification_problems(
        path, record=record, enforce_admin=False)
    assert problems == []
