"""Individual user accounts stored in the document store.

Records live under run='_auth', kind='user'. Passwords are stored only as
Argon2id hashes — plaintext never touches the database.
"""
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError

from .. import store
from . import permissions as perms

logger = logging.getLogger("fieldproof.auth.users")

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
                role: str) -> dict:
    """Create an account. New accounts always start `unverified` — the
    credential submission/decision workflow is the only route to
    `verified`, so no caller can mint a pre-verified reviewer."""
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
    if get_user_by_email(email):
        raise ValueError("a user with this email already exists")
    user = {
        "user_id": uuid.uuid4().hex,
        "full_name": full_name,
        "email": email,
        "role": role,
        "status": "active",
        "credentials_status": "unverified",
        "credentials_verified_by": "",
        "credentials_verified_at": "",
        "created_at": _now(),
        "last_login_at": "",
        "password_hash": _hasher.hash(password),
    }
    store.put(_AUTH_RUN, "user", user["user_id"], user)
    return _public(user)


def bootstrap_users_from_env() -> list:
    """Create initial accounts from FIELDPROOF_BOOTSTRAP_USERS (JSON array).

    First-boot provisioning for deployments that start with an empty user
    store (e.g. a fresh Railway/Render volume): the only way to mint the
    first administrator, since /auth/users requires an existing admin and
    self-registration is disabled in production. Runs exclusively while
    the store is empty — once any account exists it is a no-op, so the
    variable can never add accounts to an established deployment.

    Each entry: {"full_name", "email", "password", "role"}. All entries
    are validated before any account is created; malformed input raises
    so the deploy fails loudly instead of silently skipping provisioning.
    """
    raw = os.getenv("FIELDPROOF_BOOTSTRAP_USERS", "").strip()
    if not raw:
        return []
    specs = json.loads(raw)
    if not isinstance(specs, list) or not specs:
        raise ValueError("FIELDPROOF_BOOTSTRAP_USERS must be a non-empty JSON array")
    for spec in specs:
        if not isinstance(spec, dict):
            raise ValueError("each bootstrap user must be an object")
        for key in ("full_name", "email", "password", "role"):
            if not spec.get(key):
                raise ValueError(f"bootstrap user missing {key!r}")
        if spec["role"] not in perms.ROLES:
            raise ValueError(f"bootstrap role must be one of {list(perms.ROLES)}")
        if len(spec["password"]) < 12:
            raise ValueError("bootstrap password must be at least 12 characters")
    if list_users():
        logger.warning("FIELDPROOF_BOOTSTRAP_USERS is set but the user store "
                       "is not empty — skipping bootstrap")
        return []
    created = []
    for spec in specs:
        user = create_user(full_name=spec["full_name"],
                           email=spec["email"],
                           password=spec["password"],
                           role=spec["role"])
        created.append(user)
        logger.info("bootstrapped user %s (%s)", user["email"], user["role"])
    return created


def upsert_external_user(*, external_sub: str, email: str,
                        full_name: str, role: str,
                        allow_email_link: bool = False) -> dict:
    """Find-or-create a user authenticated by an external IdP (e.g. Auth0).

    External users have no password — `password_hash` stays empty so
    password login can never succeed for them. `external_sub` links the
    record to the IdP subject. Matching an existing account by email is
    only permitted when the caller has verified the IdP email
    (`allow_email_link`); an unverified email must never be able to take
    over a local account. New external accounts always start as
    `read_only_auditor` — role assignment is an administrator action.
    """
    email = (email or "").strip().lower()
    user = None
    for rec in store.all_(_AUTH_RUN, "user").values():
        same_subject = rec.get("external_sub") == external_sub \
            and external_sub
        same_verified_email = allow_email_link and email \
            and rec.get("email") == email
        if same_subject or same_verified_email:
            user = rec
            break
    if user is None:
        # Email linking was not permitted but the address is already
        # registered — refuse rather than mint a shadow account that
        # would confuse email-based lookups (e.g. password login).
        if email and get_user_by_email(email) is not None:
            raise ValueError("a user with this email already exists")
        role = "read_only_auditor"
        user = {
            "user_id": uuid.uuid4().hex,
            "full_name": (full_name or email or external_sub).strip(),
            "email": email,
            "role": role,
            "status": "active",
            "credentials_status": "unverified",
            "credentials_verified_by": "",
            "credentials_verified_at": "",
            "external_sub": external_sub,
            "external_provider": "auth0",
            "created_at": _now(),
            "last_login_at": "",
            "password_hash": "",
        }
        store.put(_AUTH_RUN, "user", user["user_id"], user)
    else:
        changed = False
        if external_sub and user.get("external_sub") != external_sub:
            user["external_sub"] = external_sub
            user["external_provider"] = "auth0"
            changed = True
        if full_name and not user.get("full_name"):
            user["full_name"] = full_name.strip()
            changed = True
        if changed:
            store.put(_AUTH_RUN, "user", user["user_id"], user)
    user["last_login_at"] = _now()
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
    # A password reset must invalidate every existing session — otherwise
    # a stolen or shared session outlives the credential change.
    from . import sessions as _sessions
    _sessions.revoke_user_sessions(user_id)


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
