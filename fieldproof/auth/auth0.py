"""Auth0 OIDC bearer-token verification.

When FIELDPROOF_AUTH0_DOMAIN and FIELDPROOF_AUTH0_AUDIENCE are configured,
RS256 JWTs issued by the Auth0 tenant are accepted as user credentials.
Tokens are verified against the tenant's JWKS endpoint; the FieldProof
user record (role, status, credentials) is still owned by FieldProof —
Auth0 only proves *who* the caller is.
"""
import jwt
from jwt import PyJWKClient

from .. import config
from . import permissions as perms, users

_jwks_client = None


def _client() -> PyJWKClient:
    """Lazily-built JWKS client for the configured Auth0 tenant."""
    global _jwks_client
    if _jwks_client is None:
        domain = config.AUTH0_DOMAIN
        if domain.startswith("http"):
            domain = domain.split("://", 1)[1].rstrip("/")
        _jwks_client = PyJWKClient(
            f"https://{domain}/.well-known/jwks.json")
    return _jwks_client


def _looks_like_jwt(token: str) -> bool:
    return token.count(".") == 2


def resolve_auth0_identity(token: str):
    """Verify an Auth0 access token and return a FieldProof identity.

    Returns None when Auth0 is not configured or the token is not a
    verifiable Auth0 JWT; raises HTTPException(401) for tokens that ARE
    Auth0-issued but invalid/expired, and for disabled accounts.
    """
    if not config.AUTH0_ENABLED or not _looks_like_jwt(token):
        return None
    from fastapi import HTTPException
    try:
        signing_key = _client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=config.AUTH0_AUDIENCE,
            issuer=_issuer(),
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
    except Exception:
        raise HTTPException(401, "invalid or expired Auth0 token")

    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise HTTPException(401, "missing Auth0 subject")

    email = (
        claims.get("email")
        or claims.get("https://fieldproof/email")
        or ""
    ).strip().lower()
    email_verified = (
        claims.get("https://fieldproof/email_verified") is True
        or claims.get("email_verified") is True
    )
    if not email_verified:
        raise HTTPException(
            401, "A verified email address is required.")
    if not email:
        raise HTTPException(401, "missing email claim")

    name = (
        claims.get("name")
        or claims.get("https://fieldproof/name")
        or " ".join(
            p for p in (claims.get("given_name"),
                        claims.get("family_name"))
            if p
        )
        or email
        or sub
    ).strip()
    # External sign-in can only provision the lowest-privilege role; an
    # administrator assigns the real FieldProof role afterwards.
    user = users.upsert_external_user(
        external_sub=sub, email=email, full_name=name,
        role="read_only_auditor", allow_email_link=True)
    if user.get("status") != "active":
        raise HTTPException(401, "account is disabled")
    ident = dict(user)
    ident["permissions"] = perms.permissions_for(user["role"])
    ident["is_user"] = True
    return ident


def _issuer() -> str:
    domain = config.AUTH0_DOMAIN
    if domain.startswith("http"):
        return domain.rstrip("/")
    return f"https://{domain}/"
