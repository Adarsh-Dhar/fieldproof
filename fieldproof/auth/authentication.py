"""Request authentication: resolves the current user or service credential.

Two identity types are supported:

- **User session**: a bearer token issued by POST /auth/login, backed by a
  revocable server-side session record. Carries user_id, role and
  credentials_status — this is what review endpoints must use.
- **Service key**: the shared FIELDPROOF_API_KEY (X-API-Key header or the
  legacy /auth/session exchange). Represents a trusted script/operator, not
  an individual — review endpoints attribute it as 'service'.

When no API key is configured (local development), endpoints fall back to
anonymous access with no user identity.
"""
import base64
import hashlib
import hmac
import json
import time

from fastapi import Header, HTTPException, Request

from .. import config
from . import auth0, permissions as perms
from . import sessions, users

ANONYMOUS_IDENTITY = {
    "user_id": "anonymous", "full_name": "", "email": "",
    "role": "developer", "status": "active",
    "credentials_status": "unverified", "is_user": False,
    "permissions": perms.permissions_for("developer"),
}

# The shared API key authenticates a trusted *service* channel, not a
# person. It gets the operational permission set but can never perform
# human decisions or reach precise ecological locations: user management,
# finding review, audit approval, remediation progress records and
# evidence.precise_locations stay exclusive to authenticated user
# sessions.
SERVICE_PERMISSIONS = perms.permissions_for("administrator") - {
    "users.manage", "users.read", "findings.review", "audits.approve",
    "remediation.update", "evidence.precise_locations",
    "biodiversity.permissions.manage", "rulebooks.verify"}

SERVICE_IDENTITY = {
    "user_id": "service", "full_name": "Service / API key", "email": "",
    "role": "service", "status": "active",
    "credentials_status": "unverified", "is_user": False,
    "permissions": set(SERVICE_PERMISSIONS),
}


def _bearer(request: Request, authorization: str | None) -> str:
    auth = authorization or request.headers.get("authorization") or ""
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    return ""


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _legacy_token_valid(token: str, api_key: str) -> bool:
    """Validate the pre-existing HMAC bearer token format."""
    secret = config.TOKEN_SECRET or api_key
    if not secret:
        return False
    try:
        payload, sig = token.rsplit(".", 1)
        expect = hmac.new(secret.encode(), payload.encode(),
                          hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            return False
        return int(json.loads(_b64d(payload)).get("exp", 0)) > time.time()
    except Exception:
        return False


def resolve_identity(request: Request, *, x_api_key: str | None = None,
                     authorization: str | None = None,
                     api_key: str | None = None) -> dict:
    """Resolve the caller's identity.

    `api_key` is the effective shared key (the api module's API_KEY, which
    tests may monkeypatch); falls back to config.API_KEY.
    """
    api_key = api_key if api_key is not None else config.API_KEY
    token = _bearer(request, authorization)
    if token:
        # A user session token takes precedence over legacy API-key tokens.
        sess = sessions.resolve_session(token)
        if sess:
            user = sessions.user_for_session(sess)
            if user and user.get("status") == "active":
                ident = dict(user)
                ident["permissions"] = perms.permissions_for(user["role"])
                ident["is_user"] = True
                ident["session_id"] = sess["session_id"]
                return ident
            raise HTTPException(401, "session is no longer valid")
        if api_key and _legacy_token_valid(token, api_key):
            return dict(SERVICE_IDENTITY)
        # Auth0-issued JWTs authenticate as individual users.
        sso = auth0.resolve_auth0_identity(token)
        if sso:
            return sso
        raise HTTPException(401, "invalid or expired token")

    if x_api_key:
        if api_key and hmac.compare_digest(x_api_key, api_key):
            return dict(SERVICE_IDENTITY)
        raise HTTPException(401, "invalid API key")

    # No credentials presented.
    if api_key:
        raise HTTPException(
            401, "authentication required "
                 "(bearer session token or X-API-Key)")
    return dict(ANONYMOUS_IDENTITY)


def current_identity(
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    """FastAPI dependency form of resolve_identity."""
    return resolve_identity(request, x_api_key=x_api_key,
                            authorization=authorization)


def require_permission(identity: dict, permission: str) -> None:
    """Enforce a permission for every identity type.

    User sessions, service keys and the development-only anonymous
    identity are all checked against their granted permission set — the
    shared API key no longer bypasses RBAC. Human review/approval and
    precise-location permissions additionally require a verified
    professional credential, and only for authenticated user sessions.
    """
    if permission not in (identity.get("permissions") or set()):
        raise HTTPException(
            403, f"identity {identity.get('user_id')!r} "
                 f"(role {identity.get('role')}) does not permit "
                 f"{permission}")
    if identity.get("is_user") and \
            not perms.credential_allows(identity, permission):
        raise HTTPException(
            403, "this action requires a verified professional credential; "
                 "ask an administrator to verify your credentials")
