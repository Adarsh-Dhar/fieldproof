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

    sub = claims.get("sub", "")
    email = (claims.get("email") or "").strip().lower()
    name = (claims.get("name")
            or " ".join(p for p in (claims.get("given_name"),
                                    claims.get("family_name")) if p)
            or email or sub).strip()
    role = claims.get(config.AUTH0_ROLE_CLAIM) or ""
    user = users.upsert_external_user(
        external_sub=sub, email=email, full_name=name, role=role)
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
