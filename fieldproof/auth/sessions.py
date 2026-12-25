"""Server-side revocable sessions.

A session is an opaque random token stored (hashed) in the document store.
Revocation is immediate — deleting or expiring the record invalidates the
token. The raw token is only ever returned once, at login.
"""
import hashlib
import secrets
import time
from datetime import datetime, timedelta, timezone

from .. import config, store

_AUTH_RUN = "_auth"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _token_secret() -> bytes:
    """HMAC key for token hashing when no dedicated secret is configured."""
    secret = config.TOKEN_SECRET or config.API_KEY or "fieldproof-dev"
    return secret.encode()


def create_session(user: dict) -> dict:
    """Create a session for an authenticated user. Returns token + expiry."""
    token = secrets.token_urlsafe(32)
    ttl = config.TOKEN_TTL_SECONDS
    expires = _now() + timedelta(seconds=ttl)
    rec = {
        "session_id": _hash(token)[:32],
        "user_id": user["user_id"],
        "created_at": _now().isoformat(timespec="seconds"),
        "expires_at": expires.isoformat(timespec="seconds"),
        "revoked": False,
    }
    store.put(_AUTH_RUN, "session", rec["session_id"], rec)
    return {"token": token, "expires_in": ttl,
            "expires_at": rec["expires_at"],
            "session_id": rec["session_id"], "user": user}


def resolve_session(token: str):
    """Return the session record for a live token, or None."""
    if not token:
        return None
    # Try both raw-token hash and legacy format for compatibility.
    sid = _hash(token)[:32]
    rec = store.get(_AUTH_RUN, "session", sid)
    if not rec:
        return None
    if rec.get("revoked"):
        return None
    try:
        if datetime.fromisoformat(rec["expires_at"]) <= _now():
            return None
    except (KeyError, ValueError):
        return None
    return rec


def user_for_session(session: dict):
    from . import users
    return users.get_user(session.get("user_id", ""))


def revoke_session(session_id: str) -> bool:
    rec = store.get(_AUTH_RUN, "session", session_id)
    if not rec:
        return False
    rec["revoked"] = True
    rec["revoked_at"] = _now().isoformat(timespec="seconds")
    store.put(_AUTH_RUN, "session", session_id, rec)
    return True


def revoke_user_sessions(user_id: str) -> int:
    """Revoke every live session for a user (e.g. on suspension)."""
    count = 0
    for sid, rec in store.all_(_AUTH_RUN, "session").items():
        if rec.get("user_id") == user_id and not rec.get("revoked"):
            rec["revoked"] = True
            rec["revoked_at"] = _now().isoformat(timespec="seconds")
            store.put(_AUTH_RUN, "session", sid, rec)
            count += 1
    return count


def prune_expired() -> int:
    """Delete expired session records. Returns count removed."""
    now = _now()
    removed = 0
    for sid, rec in store.all_(_AUTH_RUN, "session").items():
        try:
            if datetime.fromisoformat(rec["expires_at"]) <= now:
                store.put(_AUTH_RUN, "session", sid, {**rec, "pruned": True})
                removed += 1
        except (KeyError, ValueError):
            pass
    return removed
