"""Professional rulebook verification guard.

Software can enforce *that* a qualified ecologist signed off, but it
cannot establish that the methodology is scientifically correct. This
module refuses to treat a rulebook as professionally verified unless a
complete sign-off record exists and references the exact deployed rules
file (SHA-256).

The sign-off lives in a SEPARATE sidecar file — ``<rulebook>.signoff.yaml``
next to the rulebook — because embedding the record (and its hash) inside
the hashed file itself can never be self-consistent::

    # nbw-rules.yaml.signoff.yaml
    reviewer_name: "Dr A. Ecologist"
    professional_registration: "IEEM reg. no. 12345"
    verified_at: "2026-01-31"
    rulebook_sha256: "<hex digest of nbw-rules.yaml>"
    signoff_ref: "signed review PDF archived at ..."
    recorded_by: "<FieldProof administrator user_id>"
    review_decision: approved        # or approved_with_conditions

``verification_status`` in the rulebook's own ``meta`` must also read
``verified`` — the sidecar alone does not upgrade a rulebook.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

REQUIRED_FIELDS = (
    "reviewer_name",
    "professional_registration",
    "verified_at",
    "rulebook_sha256",
    "signoff_ref",
    "recorded_by",
    "review_decision",
)
VALID_DECISIONS = ("approved", "approved_with_conditions")


def rulebook_sha256(path: Path) -> str:
    """SHA-256 of the exact rulebook file bytes on disk."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def signoff_path(rulebook_path: Path) -> Path:
    """Default location of the professional sign-off record."""
    path = Path(rulebook_path)
    return path.with_name(path.name + ".signoff.yaml")


def load_signoff(rulebook_path: Path) -> dict | None:
    path = signoff_path(rulebook_path)
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def verification_problems(rulebook_path: Path,
                          *, record: dict | None = None,
                          enforce_admin: bool = True) -> list[str]:
    """Return problems that prevent treating the rulebook as verified.

    ``record`` defaults to the ``<rulebook>.signoff.yaml`` sidecar; pass
    an explicit dict to validate a record from another source (e.g. the
    document store). An empty list means the deployed file carries a
    complete, hash-matched, administrator-recorded professional sign-off.
    """
    path = Path(rulebook_path)
    problems: list[str] = []
    try:
        meta = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) \
            .get("meta") or {}
    except Exception as exc:  # noqa: BLE001 — reported, not raised
        return [f"rulebook unreadable: {exc}"]

    status = meta.get("verification_status")
    if status != "verified":
        problems.append(
            f"verification_status is {status!r}, not 'verified'")

    if record is None:
        record = load_signoff(path)
    if not isinstance(record, dict) or not record:
        problems.append(
            f"sign-off record missing (expected {signoff_path(path)})")
        return problems

    for field in REQUIRED_FIELDS:
        if not str(record.get(field) or "").strip():
            problems.append(f"sign-off.{field} is missing")

    decision = record.get("review_decision")
    if decision and decision not in VALID_DECISIONS:
        problems.append(
            f"sign-off.review_decision {decision!r} "
            f"not in {list(VALID_DECISIONS)}")

    # The sign-off must reference the exact deployed file — a rulebook
    # edited after review silently invalidates the verification.
    recorded_hash = str(record.get("rulebook_sha256") or "").strip().lower()
    if recorded_hash != rulebook_sha256(path):
        problems.append(
            "sign-off.rulebook_sha256 does not match the deployed "
            "rulebook file")

    if enforce_admin:
        recorded_by = str(record.get("recorded_by") or "").strip()
        if recorded_by:
            from ..auth import users as auth_users
            admin = auth_users.get_user(recorded_by)
            if admin is None:
                problems.append(
                    f"sign-off.recorded_by {recorded_by!r} is not a "
                    "known user")
            elif admin.get("role") != "administrator" \
                    or admin.get("status") != "active":
                problems.append(
                    "sign-off.recorded_by must be an active administrator")

    return problems


def is_verified(rulebook_path: Path) -> bool:
    """True only when the rulebook carries a complete valid sign-off."""
    return not verification_problems(rulebook_path)
