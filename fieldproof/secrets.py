"""Encrypted-at-rest storage for user-supplied provider credentials (BYOK).

Secrets live in the same SQLite document store as the rest of FieldProof but
are Fernet-encrypted before they are written. The encryption key is derived
from FIELDPROOF_TOKEN_SECRET (or FIELDPROOF_API_KEY); when neither is set —
local development only — a random key is generated once and kept beside the
database under OUTPUT so secrets still survive restarts.

Secrets are never returned by the API in full: status endpoints expose only
a last-4 hint plus who/when metadata.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets as _secrets
from datetime import datetime, timezone

from . import config, store

SECRET_RUN_PREFIX = "secrets:"


def _key_material() -> bytes:
    material = (config.TOKEN_SECRET or config.API_KEY or "").encode()
    if material:
        return material
    # Development fallback: a persisted random key so dev secrets are still
    # encrypted at rest and survive restarts. Never used when a real secret
    # is configured.
    key_file = config.OUTPUT / "provider_secrets.key"
    if key_file.exists():
        return key_file.read_bytes().strip()
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(_secrets.token_bytes(32))
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    return key_file.read_bytes().strip()


def _fernet():
    from cryptography.fernet import Fernet
    digest = hashlib.sha256(_key_material()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _run(scope: str) -> str:
    return f"{SECRET_RUN_PREFIX}{scope}"


def _hint(value: str) -> str:
    tail = value.strip()[-4:]
    return f"…{tail}" if tail else ""


def put_secret(scope: str, name: str, value: str,
               actor: str | None = None) -> dict:
    """Store an encrypted secret; returns non-sensitive metadata."""
    value = (value or "").strip()
    if not value:
        raise ValueError("secret value is empty")
    record = {
        "ciphertext": _fernet().encrypt(value.encode()).decode(),
        "hint": _hint(value),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by": actor or "",
    }
    store.put(_run(scope), "secret", name, record)
    return {k: v for k, v in record.items() if k != "ciphertext"}


def get_secret(scope: str, name: str) -> str | None:
    record = store.get(_run(scope), "secret", name)
    if not record or not record.get("ciphertext"):
        return None
    try:
        return _fernet().decrypt(record["ciphertext"].encode()).decode()
    except Exception:
        # Wrong/rotated key material — treat as absent rather than crash an
        # audit worker; the status endpoint still shows it as unconfigured.
        return None


def delete_secret(scope: str, name: str) -> bool:
    record = store.get(_run(scope), "secret", name)
    if record is None:
        return False
    store.delete(_run(scope), "secret", name)
    return True


def secret_meta(scope: str, name: str) -> dict | None:
    """Non-sensitive metadata only — never the secret or its ciphertext."""
    record = store.get(_run(scope), "secret", name)
    if record is None:
        return None
    return {"hint": record.get("hint", ""),
            "updated_at": record.get("updated_at"),
            "updated_by": record.get("updated_by", "")}


# ------------------------------------------------------------- BYOK keys ----

LLM_KEY = "gemini_api_key"
ENV_KEY = "GOOGLE_API_KEY"


def user_scope(user_id: str) -> str:
    return f"user:{user_id}"


def get_llm_key(scope: str) -> str | None:
    return get_secret(scope, LLM_KEY)


def put_llm_key(scope: str, value: str, actor: str | None = None) -> dict:
    return put_secret(scope, LLM_KEY, value, actor=actor)


def delete_llm_key(scope: str) -> bool:
    return delete_secret(scope, LLM_KEY)


def llm_key_meta(scope: str) -> dict | None:
    return secret_meta(scope, LLM_KEY)


def env_llm_key() -> str | None:
    """Deployment-level fallback: GOOGLE_API_KEY from the process env."""
    return (os.getenv(ENV_KEY) or "").strip() or None


def resolve_llm_key(*scopes: str) -> tuple[str | None, str]:
    """First configured key wins. Returns (key, source).

    Sources are 'byok:<scope>' for stored keys and 'env' for the process
    environment fallback.
    """
    for scope in scopes:
        key = get_llm_key(scope)
        if key:
            return key, f"byok:{scope}"
    env = env_llm_key()
    if env:
        return env, "env"
    return None, "none"
