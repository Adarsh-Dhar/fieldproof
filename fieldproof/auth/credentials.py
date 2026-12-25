"""Reviewer credential verification workflow.

Application role (permissions) is separate from professional qualification.
A user assigned `ecologist_reviewer` is not automatically verified — an
authorised administrator must record the verification decision here.
"""
import uuid
from datetime import datetime, timezone

from .. import store
from . import permissions as perms

_AUTH_RUN = "_auth"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def submit_credentials(user_id: str, details: dict) -> dict:
    """Reviewer submits professional information for verification."""
    from . import users
    user = users.get_user(user_id)
    if not user:
        raise KeyError("user not found")
    if user.get("role") != "ecologist_reviewer":
        raise ValueError("only ecologist reviewers submit credentials")
    rec = {
        "credential_id": uuid.uuid4().hex,
        "user_id": user_id,
        "status": "submitted",
        "details": details or {},
        "submitted_at": _now(),
        "verified_by": "",
        "verified_at": "",
        "decision_note": "",
    }
    store.put(_AUTH_RUN, "credential", rec["credential_id"], rec)
    users.set_credentials_status(user_id, "submitted")
    return rec


def list_credentials(user_id: str = "") -> list:
    recs = store.all_(_AUTH_RUN, "credential")
    out = sorted(recs.values(), key=lambda r: r.get("submitted_at") or "")
    if user_id:
        out = [r for r in out if r.get("user_id") == user_id]
    return out


def decide_credential(credential_id: str, decision: str,
                      admin_user_id: str, note: str = "") -> dict:
    """Administrator records verified/rejected/expired for a submission."""
    if decision not in ("verified", "rejected", "expired", "unverified"):
        raise ValueError("decision must be verified|rejected|expired|"
                         "unverified")
    rec = store.get(_AUTH_RUN, "credential", credential_id)
    if not rec:
        raise KeyError("credential submission not found")
    rec["status"] = decision
    rec["verified_by"] = admin_user_id
    rec["verified_at"] = _now()
    rec["decision_note"] = note
    store.put(_AUTH_RUN, "credential", credential_id, rec)
    from . import users
    users.set_credentials_status(rec["user_id"], decision,
                                 verified_by=admin_user_id)
    return rec
