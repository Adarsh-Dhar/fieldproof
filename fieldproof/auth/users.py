"""Individual user accounts stored in the document store.

Records live under run='_auth', kind='user'. Passwords are stored only as
Argon2id hashes — plaintext never touches the database.
"""
import re
import uuid
from datetime import datetime, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError

from .. import store
from . import permissions as perms

_AUTH_RUN = "_auth"
_hasher = PasswordHasher()

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _public(user: dict) -> dict:
    """User record safe to return over the API (no password hash)."""
    return {k: v for k, v in user.items() if k != "password_hash"}


def get_user(user_id: str):
    return store.get(_AUTH_RUN, "user", user_id)


def get_user_by_email(email: str):
    email = (email or "").strip().lower()
    if not email:
        return None
    for rec in store.all_(_AUTH_RUN, "user").values():
        if rec.get("email") == email:
            return rec
    return None


def list_users() -> list:
    users = store.all_(_AUTH_RUN, "user")
    return [_public(u) for u in sorted(
        users.values(), key=lambda u: u.get("created_at") or "")]


def create_user(*, full_name: str, email: str, password: str,
                role: str, credentials_status: str = "unverified") -> dict:
    full_name = (full_name or "").strip()
    email = (email or "").strip().lower()
    if not full_name:
        raise ValueError("full_name is required")
    if not _EMAIL_RE.match(email):
        raise ValueError("a valid email is required")
    if len(password or "") < 12:
        raise ValueError("password must be at least 12 characters")
    if role not in perms.ROLES:
        raise ValueError(f"role must be one of {list(perms.ROLES)}")
    if credentials_status not in perms.CREDENTIAL_STATUSES:
        raise ValueError("invalid credentials_status")
    if get_user_by_email(email):
        raise ValueError("a user with this email already exists")
    user = {
        "user_id": uuid.uuid4().hex,
        "full_name": full_name,
        "email": email,
        "role": role,
        "status": "active",
        "credentials_status": credentials_status,
        "credentials_verified_by": "",
        "credentials_verified_at": "",
        "created_at": _now(),
        "last_login_at": "",
        "password_hash": _hasher.hash(password),
    }
    store.put(_AUTH_RUN, "user", user["user_id"], user)
    return _public(user)


def authenticate(email: str, password: str):
    """Return the public user record on success, else None."""
    user = get_user_by_email(email)
    if not user or user.get("status") != "active":
        return None
    try:
        _hasher.verify(user["password_hash"], password or "")
    except (VerifyMismatchError, VerificationError):
        return None
    user["last_login_at"] = _now()
    store.put(_AUTH_RUN, "user", user["user_id"], user)
    return _public(user)


def set_password(user_id: str, password: str) -> None:
    user = get_user(user_id)
    if not user:
        raise KeyError("user not found")
    if len(password or "") < 12:
        raise ValueError("password must be at least 12 characters")
    user["password_hash"] = _hasher.hash(password)
    store.put(_AUTH_RUN, "user", user_id, user)


def update_user(user_id: str, **fields) -> dict:
    """Update mutable profile fields (role/status handled carefully)."""
    user = get_user(user_id)
    if not user:
        raise KeyError("user not found")
    for key in ("full_name", "role", "status"):
        if key in fields and fields[key] is not None:
            if key == "role" and fields[key] not in perms.ROLES:
                raise ValueError(f"role must be one of {list(perms.ROLES)}")
            if key == "status" and fields[key] not in perms.USER_STATUSES:
                raise ValueError("invalid status")
            user[key] = fields[key]
    store.put(_AUTH_RUN, "user", user_id, user)
    return _public(user)


def set_credentials_status(user_id: str, status: str,
                           verified_by: str = "") -> dict:
    """Record a credential verification decision (admin-only at API level)."""
    if status not in perms.CREDENTIAL_STATUSES:
        raise ValueError("invalid credentials_status")
    user = get_user(user_id)
    if not user:
        raise KeyError("user not found")
    user["credentials_status"] = status
    user["credentials_verified_by"] = verified_by
    user["credentials_verified_at"] = _now() if status == "verified" else ""
    store.put(_AUTH_RUN, "user", user_id, user)
    return _public(user)
