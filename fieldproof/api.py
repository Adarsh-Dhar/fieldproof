"""FieldProof HTTP API (FastAPI).

Run:  uvicorn fieldproof.api:app --port 8000

Audit execution runs in a worker thread. When the workflow reaches human
approval, the worker blocks until POST /runs/{id}/approval supplies the
decision, so the ADK session state is preserved across API requests.

PERSISTENCE: job records are stored in the SQLite document store and ADK
sessions in `FIELDPROOF_OUTPUT/adk_sessions.db` (SqliteSessionService). A
single uvicorn worker is required — audit workers are in-process threads.
On startup, jobs interrupted by a restart are recovered: audits paused at the
human-review step resume automatically once their persisted session is found;
audits interrupted mid-pipeline are marked `interrupted` and should be
re-audited.

Auth: set FIELDPROOF_API_KEY to require authentication. POST /auth/session
exchanges the key for a short-lived bearer token (the frontend stores it in
localStorage — the secret itself is never shipped in browser code). The raw
`X-API-Key` header is also accepted for scripts. CORS origins come from
FIELDPROOF_CORS (comma-separated).

Rate limiting: per-client-IP sliding window, FIELDPROOF_RATE_LIMIT requests
per minute generally and FIELDPROOF_UPLOAD_RATE_LIMIT for file uploads.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import tempfile
import threading
import time
import uuid
import zipfile
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

# Local convenience: uvicorn does not read .env itself, so load the
# repo-root env file before `config` snapshots os.environ. Skipped under
# pytest (tests set their own env) and when FIELDPROOF_NO_DOTENV=1.
import sys as _sys
if "pytest" not in _sys.modules and os.getenv("FIELDPROOF_NO_DOTENV") != "1":
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except Exception:
        pass

from fastapi import (Depends, FastAPI, File, Form, Header, HTTPException,
                     Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse

from . import cli, config, geo_privacy, observability, reliability, secrets as secret_store, store
from .biodiversity import licensing as biodiversity_licensing
from .biodiversity import service as biodiversity
from .biodiversity import privacy as biodiversity_privacy
from .biodiversity import schemas as biodiversity_schemas
from .tenancy import access as tenancy_access
from .tenancy import membership as tenancy_membership
from .tenancy import validation as tenancy_validation
from .tenancy import workspaces as tenancy_workspaces
from .auth import authentication as authn
from .auth import credentials as auth_credentials
from .auth import sessions as auth_sessions
from .auth import users as auth_users
from .ingest import project_dir
from .surveys import verification as rulebook_verification
from .surveys.registry import (DEFAULT_ID, get_module, list_modules,
                               module_for_meta, serialize)
from .surveys.rulebooks import load_rulebook, rulebook_path
from .readiness import inspect_project
from .schemas import (ActionStatusIn, EvidenceRequestFulfilIn,
                      EvidenceRequestIn, FindingReviewIn)

API_KEY = config.API_KEY
CORS_ORIGINS = config.cors_origins()

logger = logging.getLogger("fieldproof.api")

@asynccontextmanager
async def _lifespan(_app):
    # Fail closed: a production deployment without proper secrets/CORS
    # refuses to start rather than serving unauthenticated traffic.
    config.require_production_config()
    # First-boot account provisioning (no-op unless
    # FIELDPROOF_BOOTSTRAP_USERS is set and the user store is empty).
    bootstrapped = auth_users.bootstrap_users_from_env()
    if bootstrapped:
        logger.info("bootstrapped %d user account(s)", len(bootstrapped))
    _recover_jobs()
    # Clear active-job reservations left behind by a crash, then expire
    # stale login sessions.
    for _project, _api_id in store.stale_active_jobs():
        store.release_active_job(_api_id)
    try:
        auth_sessions.prune_expired()
    except Exception:
        pass
    # Optional in-process scheduled off-site backups. Runs in the same
    # backend that owns the persistent disk; requires a single instance.
    backup_task = None
    if config.BACKUP_INTERVAL_SECONDS > 0:
        from scripts.backup_scheduler import backup_loop
        if (not os.getenv("FIELDPROOF_BACKUP_S3_BUCKET")
                or not os.getenv("FIELDPROOF_BACKUP_PASSPHRASE")):
            raise RuntimeError(
                "Scheduled backups are enabled but S3 bucket "
                "or encryption passphrase is missing.")
        if config.BACKUP_INTERVAL_SECONDS < 3600:
            raise RuntimeError(
                "FIELDPROOF_BACKUP_INTERVAL_SECONDS must be at least 3600")
        backup_task = asyncio.create_task(
            backup_loop(
                config.BACKUP_INTERVAL_SECONDS,
                config.BACKUP_RETRY_SECONDS,
                config.BACKUP_STATE_FILE,
            )
        )
    try:
        yield
    finally:
        if backup_task:
            backup_task.cancel()
            try:
                await backup_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="FieldProof", version="2.2", lifespan=_lifespan,
             description="Evidence audit API for England NBW bat surveys")


class RateLimitMiddleware:
    """Per-client sliding-window rate limit (pure ASGI, no extra deps).

    ``scope["client"]`` is populated by the server: run uvicorn with
    ``--proxy-headers --forwarded-allow-ips=<trusted proxies>`` so the
    real originating IP is used when requests arrive via a reverse
    proxy. Client-supplied forwarding headers are never trusted directly
    here — that decision belongs to the ASGI server's trusted-proxy
    configuration.
    """

    _SWEEP_EVERY = 512

    def __init__(self, app, general=None, upload=None, login=None, window=60.0):
        self.app = app
        self.general = general or config.RATE_LIMIT_PER_MIN
        self.upload = upload or config.UPLOAD_RATE_LIMIT_PER_MIN
        self.login = login or config.LOGIN_RATE_LIMIT_PER_MIN
        self.window = window
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()
        self._ops = 0

    def _sweep(self, now: float) -> None:
        """Drop buckets whose newest hit has aged out (caller holds lock)."""
        cutoff = now - self.window
        stale = [k for k, v in self._hits.items()
                 if not v or v[-1] < cutoff]
        for k in stale:
            self._hits.pop(k, None)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "GET")
        path = scope.get("path", "")
        is_upload = method == "POST" and path.endswith("/files")
        is_login = method == "POST" and path == "/auth/login"
        limit = (self.login if is_login else
                 self.upload if is_upload else self.general)
        client = (scope.get("client") or ("unknown", 0))[0]
        bucket = f"{client}:auth-login" if is_login else client
        now = time.monotonic()
        with self._lock:
            self._ops += 1
            if self._ops % self._SWEEP_EVERY == 0:
                self._sweep(now)
            hits = self._hits.setdefault(bucket, deque())
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= limit:
                resp = JSONResponse(
                    {"detail": {"code": ("UPLOAD_RATE_LIMITED" if is_upload
                                           else "LOGIN_RATE_LIMITED" if is_login
                                           else "RATE_LIMITED"),
                                "message": ("Too many files are being uploaded."
                                            if is_upload else
                                            "Too many sign-in attempts. Try again later."
                                            if is_login else
                                            "Rate limit exceeded."),
                                "retry_after_seconds": int(self.window)}},
                    status_code=429,
                    headers={"Retry-After": str(int(self.window))})
                await resp(scope, receive, send)
                return
            hits.append(now)
        await self.app(scope, receive, send)


# Rate limiter sits inside CORS so preflight OPTIONS never consume quota.
app.add_middleware(RateLimitMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

# Paths reachable without credentials even when auth is enabled.
AUTH_PUBLIC_PATHS = {"/auth/session", "/auth/login",
                     "/auth/config", "/healthz", "/readyz"}


def _auth(request: Request,
          x_api_key: str | None = Header(default=None),
          authorization: str | None = Header(default=None)):
    public_paths = AUTH_PUBLIC_PATHS
    if config.ALLOW_SELF_REGISTRATION:
        public_paths = AUTH_PUBLIC_PATHS | {"/auth/register"}
    if request.url.path in public_paths:
        return
    identity = authn.resolve_identity(
        request, x_api_key=x_api_key, authorization=authorization,
        api_key=API_KEY)
    request.state.identity = identity
    tenancy_access.enforce_request(
        identity, request.url.path, request.query_params)


# Apply auth to every route. This MUST be registered before any @app
# routes are defined: FastAPI captures router dependencies when each
# route's dependant is built, so appending later leaves earlier routes
# (all of /auth/*) without request.state.identity. resolve_identity
# returns the development anonymous identity when no API key is
# configured, so local development keeps working while production
# (API key set) enforces credentials.
app.router.dependencies.append(Depends(_auth))

# api run id -> live audit state (threading primitives; durable state is in store)
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()

# Shared persistent ADK session store. SqliteSessionService holds asyncio
# primitives bound to the event loop that first uses them, and each audit
# worker runs its own asyncio.run loop — so keep one instance per worker
# thread rather than one per process. All instances point at the same
# SQLite file, so sessions still persist across restarts.
_SESSION_LOCAL = threading.local()

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff"}
EVIDENCE_SUFFIXES = {".pdf", ".docx", ".md", ".txt", ".csv", ".geojson",
                     ".json"}
ALLOWED_UPLOAD_SUFFIXES = IMAGE_SUFFIXES | EVIDENCE_SUFFIXES
UPLOAD_MODES = {"evidence", "photos"}
SEASONS = {"spring", "summer", "autumn", "winter"}
# Job statuses that mean "the worker is (or was) alive". Anything else is final.
LIVE_STATUSES = {"starting", "running", "awaiting_approval", "cancelling"}


def _session_service():
    svc = getattr(_SESSION_LOCAL, "service", None)
    if svc is None:
        from google.adk.sessions.sqlite_session_service import (
            SqliteSessionService)
        svc = SqliteSessionService(db_path=str(config.adk_db_path()))
        _SESSION_LOCAL.service = svc
    return svc


# ---------------------------------------------------------------- auth ----

def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _token_secret() -> str:
    """Secret used to sign legacy bearer tokens. Prefers the dedicated
    FIELDPROOF_TOKEN_SECRET; falls back to API_KEY for development."""
    return config.TOKEN_SECRET or API_KEY


def _make_token(ttl: int) -> str:
    payload = _b64e(json.dumps({"exp": int(time.time()) + ttl}).encode())
    sig = hmac.new(_token_secret().encode(), payload.encode(),
                   hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _token_valid(token: str) -> bool:
    try:
        payload, sig = token.rsplit(".", 1)
        expect = hmac.new(_token_secret().encode(), payload.encode(),
                          hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            return False
        return int(json.loads(_b64d(payload)).get("exp", 0)) > time.time()
    except Exception:
        return False


class LoginIn(BaseModel):
    api_key: str


@app.get("/auth/config")
def auth_config():
    """Public auth configuration for the frontend.

    Tells the SPA whether SSO (Auth0) is enabled and which tenant/audience
    to request tokens for. Contains no secrets — the Auth0 client ID and
    domain are public by design.
    """
    return {
        "api_key_auth": bool(API_KEY),
        "registration_enabled": bool(config.ALLOW_SELF_REGISTRATION),
        "auth0": {
            "enabled": config.AUTH0_ENABLED,
            "domain": config.AUTH0_DOMAIN,
            "audience": config.AUTH0_AUDIENCE,
            "client_id": config.AUTH0_CLIENT_ID,
        } if config.AUTH0_ENABLED else {"enabled": False},
    }


@app.post("/auth/session")
def login(body: LoginIn):
    """Exchange the shared API key for a short-lived bearer token."""
    if not API_KEY:
        raise HTTPException(400, "server has no FIELDPROOF_API_KEY configured; "
                                 "authentication is disabled")
    if not hmac.compare_digest(body.api_key, API_KEY):
        raise HTTPException(401, "invalid API key")
    return {"token": _make_token(config.TOKEN_TTL_SECONDS),
            "expires_in": config.TOKEN_TTL_SECONDS}


# ------------------------------------------------ individual user accounts ----

class UserLoginIn(BaseModel):
    email: str
    password: str


class UserRegisterIn(BaseModel):
    full_name: str
    email: str
    password: str


@app.post("/auth/register", status_code=201)
def user_register(body: UserRegisterIn):
    """Opt-in self-service sign-up; new accounts are read-only and unverified."""
    if not config.ALLOW_SELF_REGISTRATION:
        raise HTTPException(404, "self-service registration is disabled")
    try:
        user = auth_users.create_user(
            full_name=body.full_name, email=body.email,
            password=body.password, role="read_only_auditor")
    except ValueError as e:
        msg = str(e)
        raise HTTPException(409 if "already exists" in msg else 422, msg)
    sess = auth_sessions.create_session(user)
    return {"token": sess["token"], "expires_in": sess["expires_in"],
            "expires_at": sess["expires_at"], "user": sess["user"]}


# Account-level login throttling: the per-IP middleware bucket can be
# evaded by rotating source addresses, so /auth/login ALSO enforces an
# independent per-account budget. Keys are HMACs of the normalised email —
# raw addresses are never stored in the limiter.
_LOGIN_WINDOW = 60.0
_login_hits: dict[str, deque] = {}
_login_lock = threading.Lock()


def _login_account_key(email: str) -> str:
    secret = (config.TOKEN_SECRET or config.API_KEY
              or "fieldproof-dev").encode()
    return hmac.new(secret, (email or "").strip().lower().encode(),
                    hashlib.sha256).hexdigest()[:32]


def _login_account_limited(email: str) -> bool:
    """Record a login attempt for `email`; True when over budget."""
    now = time.monotonic()
    key = "acct:" + _login_account_key(email)
    with _login_lock:
        if len(_login_hits) > 10000:  # bounded: sweep stale buckets
            cutoff = now - _LOGIN_WINDOW
            for k in [k for k, v in _login_hits.items()
                      if not v or v[-1] < cutoff]:
                _login_hits.pop(k, None)
        hits = _login_hits.setdefault(key, deque())
        while hits and now - hits[0] > _LOGIN_WINDOW:
            hits.popleft()
        if len(hits) >= config.LOGIN_RATE_LIMIT_PER_MIN:
            return True
        hits.append(now)
        return False


@app.post("/auth/login")
def user_login(body: UserLoginIn):
    """Individual login: email + password → revocable session token."""
    if _login_account_limited(body.email):
        raise HTTPException(
            429, "too many sign-in attempts for this account; "
                 "try again later")
    user = auth_users.authenticate(body.email, body.password)
    if not user:
        raise HTTPException(401, "invalid email or password")
    sess = auth_sessions.create_session(user)
    return {"token": sess["token"], "expires_in": sess["expires_in"],
            "expires_at": sess["expires_at"], "user": sess["user"]}


@app.post("/auth/logout")
def user_logout(request: Request):
    identity = getattr(request.state, "identity", None) or {}
    sid = identity.get("session_id")
    if sid:
        auth_sessions.revoke_session(sid)
    return {"revoked": bool(sid)}


@app.get("/auth/me")
def auth_me(request: Request):
    identity = getattr(request.state, "identity", None)
    if not identity:
        raise HTTPException(401, "not authenticated")
    # Never echo credential material back to the client.
    public = {k: v for k, v in identity.items()
              if k not in ("permissions", "password_hash")}
    return public | {
        "permissions": sorted(identity.get("permissions") or [])}


class UserCreateIn(BaseModel):
    full_name: str
    email: str
    password: str
    role: str
    # credentials_status is intentionally absent: new accounts always start
    # unverified; only the credential decision workflow can verify them.


class UserUpdateIn(BaseModel):
    full_name: str | None = None
    role: str | None = None
    status: str | None = None


class CredentialSubmitIn(BaseModel):
    details: dict = Field(default_factory=dict)


class CredentialDecisionIn(BaseModel):
    decision: str
    note: str = ""


def _admin_identity(request: Request) -> dict:
    ident = getattr(request.state, "identity", None)
    if not ident or not ident.get("is_user"):
        raise HTTPException(403, "an authenticated administrator account is "
                                 "required for user management")
    authn.require_permission(ident, "users.manage")
    return ident


@app.get("/auth/users")
def list_auth_users(request: Request):
    _admin_identity(request)
    return {"users": auth_users.list_users()}


@app.post("/auth/users", status_code=201)
def create_auth_user(request: Request, body: UserCreateIn):
    admin = _admin_identity(request)
    try:
        return auth_users.create_user(
            full_name=body.full_name, email=body.email,
            password=body.password, role=body.role)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/auth/users/{user_id}")
def update_auth_user(request: Request, user_id: str, body: UserUpdateIn):
    _admin_identity(request)
    try:
        before = auth_users.get_user(user_id)
        updated = auth_users.update_user(
            user_id, full_name=body.full_name, role=body.role,
            status=body.status)
        # Revoke existing sessions on role changes and suspension/disable so
        # stale browser tokens cannot retain old permissions or revive later.
        role_changed = bool(before and body.role and
                            before.get("role") != body.role)
        deactivated = bool(body.status and body.status != "active")
        if role_changed or deactivated:
            auth_sessions.revoke_user_sessions(user_id)
        return updated
    except KeyError:
        raise HTTPException(404, "user not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/auth/users/{user_id}/credentials")
def submit_credentials(request: Request, user_id: str,
                       body: CredentialSubmitIn):
    """A reviewer submits professional credential details for verification."""
    ident = getattr(request.state, "identity", None) or {}
    # Only authenticated user sessions may submit: the service key and
    # anonymous callers are not people and cannot hold credentials.
    if not ident.get("is_user"):
        raise HTTPException(
            403, "an authenticated user account is required to submit "
                 "credentials")
    # Users may submit for themselves; admins may submit on behalf.
    if ident.get("user_id") != user_id:
        _admin_identity(request)
    try:
        return auth_credentials.submit_credentials(user_id, body.details)
    except KeyError:
        raise HTTPException(404, "user not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/auth/credentials")
def list_credentials(request: Request):
    ident = getattr(request.state, "identity", None) or {}
    if ident.get("is_user") and ident.get("role") != "administrator":
        # Non-admin users see only their own submissions.
        return {"credentials": auth_credentials.list_credentials(
            ident.get("user_id", ""))}
    _admin_identity(request) if not ident.get("is_user") else None
    return {"credentials": auth_credentials.list_credentials()}


@app.post("/auth/credentials/{credential_id}/decision")
def decide_credential(request: Request, credential_id: str,
                      body: CredentialDecisionIn):
    admin = _admin_identity(request)
    try:
        return auth_credentials.decide_credential(
            credential_id, body.decision, admin["user_id"], body.note)
    except KeyError:
        raise HTTPException(404, "credential submission not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


# ------------------------------------------------------ tenancy (workspaces) --
# Workspace isolation is opt-in: a workspace with no active members is a
# shared/open workspace. Recording the first membership restricts it to
# members (the administrator role remains a trusted operator).

class WorkspaceIn(BaseModel):
    name: str
    workspace_id: str = ""


class MembershipIn(BaseModel):
    workspace_id: str
    user_id: str
    role: str = "member"
    status: str = "active"


@app.get("/tenancy/workspaces")
def tenancy_list_workspaces(request: Request):
    _admin_identity(request)
    counts = tenancy_membership.workspace_member_counts()
    projects = tenancy_workspaces.project_workspace_map()
    ws_projects: dict[str, int] = {}
    for pid in projects.values():
        ws_projects[pid] = ws_projects.get(pid, 0) + 1
    # Unmapped projects belong to the default workspace.
    unmapped = 0
    if config.PROJECTS.is_dir():
        mapped = set(projects)
        unmapped = sum(1 for p in config.PROJECTS.iterdir()
                       if p.is_dir() and p.name not in mapped)
    ws_projects[tenancy_workspaces.DEFAULT_WS] = \
        ws_projects.get(tenancy_workspaces.DEFAULT_WS, 0) + unmapped
    return {"workspaces": [
        {**w, "active_members": counts.get(w["workspace_id"], 0),
         "restricted": counts.get(w["workspace_id"], 0) > 0,
         "project_count": ws_projects.get(w["workspace_id"], 0)}
        for w in tenancy_workspaces.list_workspaces()]}


@app.post("/tenancy/workspaces", status_code=201)
def tenancy_create_workspace(request: Request, body: WorkspaceIn):
    _admin_identity(request)
    try:
        return tenancy_workspaces.create_workspace(
            body.name, body.workspace_id or None)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/tenancy/memberships")
def tenancy_list_memberships(request: Request, workspace_id: str = ""):
    _admin_identity(request)
    members = [m for m in store.all_("_tenancy", "workspace_membership").values()
               if not m.get("deleted")
               and (not workspace_id or m.get("workspace_id") == workspace_id)]
    return {"memberships": sorted(
        members, key=lambda m: (m.get("workspace_id", ""),
                                m.get("user_id", "")))}


@app.put("/tenancy/memberships")
def tenancy_set_membership(request: Request, body: MembershipIn):
    _admin_identity(request)
    try:
        return tenancy_membership.set_membership(
            body.workspace_id, body.user_id, body.role, body.status)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/tenancy/memberships/{workspace_id}/{user_id}")
def tenancy_remove_membership(request: Request, workspace_id: str,
                              user_id: str):
    _admin_identity(request)
    if not tenancy_membership.remove_membership(workspace_id, user_id):
        raise HTTPException(404, "membership not found")
    return {"removed": True}


class ProjectWorkspaceIn(BaseModel):
    workspace_id: str


@app.put("/tenancy/projects/{project}/workspace")
def tenancy_assign_project(request: Request, project: str,
                           body: ProjectWorkspaceIn):
    """Move a project into a workspace (admin). Projects without an
    explicit assignment belong to the shared default workspace."""
    _admin_identity(request)
    _project_dir_or_404(project)
    try:
        tenancy_workspaces.assign_project(project, body.workspace_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return {"project": project, "workspace_id": body.workspace_id}


@app.get("/tenancy/me")
def tenancy_me(request: Request):
    """The caller's workspace memberships (any authenticated user)."""
    ident = _identity(request)
    if not ident.get("is_user"):
        return {"workspaces": [], "unrestricted": True}
    memberships = [m for m in tenancy_membership.memberships_for(
        ident.get("user_id", "")) if m.get("status") == "active"]
    return {"workspaces": [
        {"workspace_id": m["workspace_id"], "role": m.get("role", "member")}
        for m in memberships],
        "unrestricted": tenancy_access._unrestricted(ident)}


# ------------------------------------------------- BYOK provider keys ----
#
# Live audits need a Gemini credential. Users can bring their own key
# (BYOK): authenticated users store a personal key; service/anonymous
# callers and administrators can manage the deployment-wide key. A
# process-level GOOGLE_API_KEY remains as an environment fallback. Keys
# are Fernet-encrypted at rest and never returned by the API.


class LlmKeyIn(BaseModel):
    api_key: str = ""


DEPLOYMENT_KEY_SCOPE = "deployment"


def _key_scope(ident: dict) -> tuple[str, bool]:
    """(storage scope, is_personal) for the caller's BYOK slot."""
    if ident.get("is_user") and ident.get("user_id"):
        return secret_store.user_scope(ident["user_id"]), True
    return DEPLOYMENT_KEY_SCOPE, False


def _key_status_payload(ident: dict) -> dict:
    scope, personal = _key_scope(ident)
    # Effective resolution mirrors audit start: personal -> deployment -> env.
    scopes = ([scope, DEPLOYMENT_KEY_SCOPE] if personal
              else [DEPLOYMENT_KEY_SCOPE])
    key, source = secret_store.resolve_llm_key(*scopes)
    meta = secret_store.llm_key_meta(scope)
    dep_meta = secret_store.llm_key_meta(DEPLOYMENT_KEY_SCOPE)
    can_manage_deployment = "users.manage" in (
        ident.get("permissions") or set())
    return {
        "configured": bool(key),
        "source": ("personal" if source.startswith("byok:user:")
                   else "deployment" if source.startswith("byok:")
                   else source),
        "key_source_detail": source,
        "hint": meta.get("hint", "") if meta else "",
        "updated_at": (meta or {}).get("updated_at"),
        "updated_by": (meta or {}).get("updated_by", ""),
        "deployment_configured": bool(dep_meta or secret_store.env_llm_key()),
        "deployment_hint": (dep_meta or {}).get("hint", ""),
        "can_manage_deployment": bool(can_manage_deployment),
        "model": config.MODEL,
        "env_fallback": bool(secret_store.env_llm_key()),
    }


@app.get("/settings/llm-key")
def llm_key_status(request: Request = None):
    """Whether a Gemini credential is available for live audits.

    Never returns the key itself — only a last-4 hint and metadata.
    """
    ident = _require(request, "audits.read")
    return _key_status_payload(ident)


@app.put("/settings/llm-key")
def llm_key_set(body: LlmKeyIn, request: Request = None):
    """Store the caller's Gemini API key (BYOK), encrypted at rest."""
    ident = _require(request, "audits.run")
    key = (body.api_key or "").strip()
    if len(key) < 20 or any(ch.isspace() for ch in key):
        raise HTTPException(
            422, "that does not look like a Gemini API key "
                 "(expected a long token without spaces)")
    scope, personal = _key_scope(ident)
    if not personal:
        # Service/anonymous callers write the shared deployment key —
        # restrict to administrators so a leaked service key cannot
        # silently replace the org-wide credential.
        authn.require_permission(ident, "users.manage")
        scope = DEPLOYMENT_KEY_SCOPE
    meta = secret_store.put_llm_key(
        scope, key,
        actor=ident.get("full_name") or ident.get("user_id") or "unknown")
    _audit_sensitive_access("llm_key", "llm_key_set", request,
                            scope=scope, hint=meta.get("hint", ""))
    return {"stored": True, "scope": scope, **meta}


@app.delete("/settings/llm-key")
def llm_key_delete(scope: str = "", request: Request = None):
    """Remove a stored BYOK key. Users remove their personal key;
    ?scope=deployment removes the shared key (administrators only)."""
    ident = _require(request, "audits.run")
    personal_scope, personal = _key_scope(ident)
    if scope == "deployment":
        authn.require_permission(ident, "users.manage")
        target = DEPLOYMENT_KEY_SCOPE
    elif scope in ("", "personal", "user"):
        target = personal_scope if personal else DEPLOYMENT_KEY_SCOPE
        if not personal:
            authn.require_permission(ident, "users.manage")
    else:
        raise HTTPException(400, "scope must be 'personal' or 'deployment'")
    removed = secret_store.delete_llm_key(target)
    _audit_sensitive_access("llm_key", "llm_key_delete", request,
                            scope=target, removed=removed)
    return {"removed": removed, "scope": target}


@app.post("/settings/llm-key/test")
def llm_key_test(request: Request = None):
    """Connectivity check: list models with the caller's effective key.

    Validates authentication and key acceptance without consuming model
    quota — a billing/quota failure still surfaces here as an error.
    """
    ident = _require(request, "audits.run")
    scope, personal = _key_scope(ident)
    scopes = [scope, DEPLOYMENT_KEY_SCOPE] if personal else [DEPLOYMENT_KEY_SCOPE]
    key, source = secret_store.resolve_llm_key(*scopes)
    if not key:
        raise HTTPException(
            409, "no Gemini API key configured — add one above or set "
                 "GOOGLE_API_KEY on the server")
    try:
        from google import genai
        client = genai.Client(api_key=key)
        models = [m.name for m in client.models.list()]
    except Exception as e:
        return {"ok": False, "source": source,
                "error": str(e)[:300]}
    return {"ok": True, "source": source,
            "model_count": len(models),
            "configured_model_available": any(
                config.MODEL in (m or "") for m in models)}


@app.get("/healthz")
def healthz():
    return {"ok": True, "backend": config.build_info()}


@app.get("/readyz")
def readyz():
    """Readiness probe: verifies DB access/writability, directories and
    configuration. Returns 503 with per-check detail when not ready."""
    checks = {}

    def _run(name, fn):
        try:
            checks[name] = {"ok": True, "detail": fn()}
        except Exception as e:
            checks[name] = {"ok": False, "detail": str(e)}

    def _db_check():
        store.put("_health", "probe", "readyz",
                  {"at": _utcnow_iso()})
        store.get("_health", "probe", "readyz")
        return "ok"

    _run("database", _db_check)
    _run("database_integrity",
         lambda: "ok" if store.quick_check() else "quick_check failed")
    _run("projects_dir", lambda: (
        "ok" if config.PROJECTS.is_dir() else "missing"))
    _run("output_dir", lambda: (
        "ok" if _output_writable() else "not writable"))
    _run("configuration",
         lambda: "ok" if not config.validate_production_config()
         else "; ".join(config.validate_production_config()))
    if config.ENFORCE_TENANCY:
        def _tenancy_check():
            problems = tenancy_validation.validate_tenancy()
            if problems:
                raise RuntimeError("; ".join(problems))
            return "ok"
        _run("tenancy", _tenancy_check)
    if config.REQUIRE_REFERENCE_DATA:
        def _reference_data_check():
            from .biodiversity import db as reference_db

            if not reference_db.db_ready():
                raise RuntimeError(
                    "Reference database is missing. "
                    "Run the reference-data bootstrap.")

            with reference_db.connect() as conn:
                if reference_db.provider() == "turso":
                    count = conn.execute(
                        "SELECT COUNT(*) FROM external_reference_records"
                    ).fetchone()[0]
                    dataset_count = conn.execute(
                        "SELECT COUNT(*) FROM external_reference_datasets"
                    ).fetchone()[0]
                else:
                    integrity = conn.execute(
                        "PRAGMA quick_check"
                    ).fetchone()

                    if not integrity or integrity[0] != "ok":
                        raise RuntimeError(
                            "Reference database integrity check failed."
                        )

                    count = conn.execute(
                        "SELECT COUNT(*) FROM external_reference_records"
                    ).fetchone()[0]

                    dataset_count = conn.execute(
                        "SELECT COUNT(*) FROM external_reference_datasets"
                    ).fetchone()[0]

                if count <= 0 or dataset_count <= 0:
                    raise RuntimeError(
                        "Reference database is empty or unregistered."
                    )

                return {
                    "provider": reference_db.provider(),
                    "records": count,
                    "datasets": dataset_count,
                    "status": "available",
                }

        _run("reference_data", _reference_data_check)
    ready = all(c["ok"] for c in checks.values())
    return JSONResponse(
        {"ready": ready, "checks": checks,
         "backend": config.build_info()},
        status_code=200 if ready else 503)


def _output_writable() -> bool:
    try:
        config.OUTPUT.mkdir(parents=True, exist_ok=True)
        probe = config.OUTPUT / ".readyz-probe"
        probe.write_text("ok")
        probe.unlink()
        return True
    except Exception:
        return False


def _identity(request: Request | None) -> dict:
    """Caller identity for review endpoints.

    Authenticated user sessions take precedence; the shared API key maps to
    a service identity; with auth disabled (development) the caller is an
    anonymous developer identity. Submitted reviewer names are only used as
    a fallback for non-user identities — never trusted for user sessions.
    """
    ident = getattr(getattr(request, "state", None), "identity", None)
    if ident:
        return ident
    # No identity resolved (auth dependency absent or direct calls in
    # development/tests): the anonymous developer identity, which only
    # exists when no API key is configured.
    return dict(authn.ANONYMOUS_IDENTITY)


def _caller_workspace_id(ident: dict, requested: str = "") -> str:
    """Workspace a new project should belong to: an explicit request
    (membership-checked), else the caller's first active membership, else
    the shared default workspace."""
    ws_id = (requested or "").strip()
    if ws_id:
        if tenancy_workspaces.get_workspace(ws_id) is None:
            raise HTTPException(404, f"unknown workspace {ws_id!r}")
    else:
        member_ws = [m["workspace_id"] for m in
                     tenancy_membership.memberships_for(
                         ident.get("user_id", ""))
                     if m.get("status") == "active"]
        ws_id = (member_ws[0] if member_ws
                 else tenancy_workspaces.ensure_default())
    if not tenancy_access._unrestricted(ident) and \
            tenancy_access.workspace_restricted(ws_id) and \
            not tenancy_membership.is_active_member(
                ident.get("user_id", ""), ws_id):
        raise HTTPException(
            403, "you are not a member of the target workspace")
    return ws_id


def _require(request: Request | None, permission: str) -> dict:
    """Enforce an RBAC permission on the caller; return their identity."""
    ident = _identity(request)
    authn.require_permission(ident, permission)
    return ident


def _precise_allowed(request: Request | None) -> bool:
    """True when the caller may see precise ecological locations."""
    return geo_privacy.identity_allows_precise(_identity(request))


def _audit_sensitive_access(run: str, action: str, request: Request,
                            **extra) -> None:
    """Append an access/export audit record for sensitive data events."""
    ident = _identity(request)
    store.put(run, "access_event", uuid.uuid4().hex, {
        "event": action, "at": _utcnow_iso(),
        "actor_id": ident.get("user_id"),
        "actor_role": ident.get("role"),
        "is_user": bool(ident.get("is_user")), **extra})


def _actor_fields(request: Request, body_reviewer: str = "",
                  body_role: str = "") -> dict:
    """Reviewer attribution for human review records.

    For authenticated users the identity ALWAYS comes from the session —
    client-supplied names are ignored. For service/anonymous callers the
    submitted fields are kept for backward compatibility.
    """
    ident = _identity(request)
    if ident.get("is_user"):
        return {"reviewer": ident.get("full_name") or ident["user_id"],
                "declared_role": ident.get("role", ""),
                "actor_id": ident.get("user_id"),
                "actor_role": ident.get("role", ""),
                "credentials_status": ident.get("credentials_status", "")}
    reviewer = (body_reviewer or "").strip()
    if not reviewer:
        raise HTTPException(422, "reviewer identity is required")
    return {"reviewer": reviewer,
            "declared_role": (body_role or "").strip(),
            "actor_id": ident.get("user_id", "anonymous"),
            "actor_role": ident.get("role", ""),
            "credentials_status": ident.get("credentials_status", "")}


class ProjectIn(BaseModel):
    name: str
    lat: float
    lon: float
    jurisdiction: str = "England"
    # Blank means "NBW" on create and "keep the current one" on update.
    survey_type: str = ""
    survey_module_id: str = ""
    timezone: str = "Europe/London"
    as_of: str = ""
    required_seasons: list[str] = Field(default_factory=list)
    data_classification: str = "unspecified"
    # Optional target workspace; blank means the caller's workspace
    # (first active membership) or the shared default workspace.
    workspace_id: str = ""

    @field_validator("lat")
    @classmethod
    def _lat(cls, v):
        if not -90 <= v <= 90:
            raise ValueError("lat must be within -90..90")
        return v

    @field_validator("lon")
    @classmethod
    def _lon(cls, v):
        if not -180 <= v <= 180:
            raise ValueError("lon must be within -180..180")
        return v

    @field_validator("jurisdiction")
    @classmethod
    def _jurisdiction(cls, v):
        if v != "England":
            raise ValueError("FieldProof audits England projects only")
        return v

    @model_validator(mode="after")
    def _survey_module(self):
        if self.survey_type or self.survey_module_id:
            module = module_for_meta({
                "survey_type": self.survey_type,
                "survey_module_id": self.survey_module_id})
            self.survey_type = module.survey_type
            self.survey_module_id = module.id
        return self

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v):
        if v != "Europe/London":
            raise ValueError("FieldProof requires the Europe/London timezone")
        return v

    @field_validator("required_seasons")
    @classmethod
    def _seasons(cls, v):
        bad = [s for s in v if s not in SEASONS]
        if bad:
            raise ValueError(f"unknown seasons: {bad}; expected subset of "
                             f"{sorted(SEASONS)}")
        return v


class ApprovalIn(BaseModel):
    decision: str
    # Optional for authenticated sessions — the server derives the approver
    # identity from the session token and ignores this field.
    reviewer: str = ""
    comment: str = ""
    acknowledge: bool = False


class CancelIn(BaseModel):
    reason: str = ""


def _job(api_id: str) -> dict:
    with _JOBS_LOCK:
        if api_id not in _JOBS:
            raise HTTPException(404, "unknown run")
        return _JOBS[api_id]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _persist(api_id: str, status: str, **extra) -> None:
    job = _JOBS.get(api_id) or {}
    now = _utcnow_iso()
    prev = store.jobs().get(api_id) or {}
    rec = {"api_run_id": api_id, "project": job.get("project"),
           "status": status,
           "mode": "offline" if job.get("offline") else "live",
           "offline": bool(job.get("offline")),
           # Preserve the original creation time across status updates and
           # stamp modification/finish times for the dashboard timeline.
           "created_at": prev.get("created_at") or now,
           "updated_at": now,
           # Preserve audit-creator attribution across status updates for
           # separation-of-duties checks after a restart.
           "created_by": prev.get("created_by") or job.get("created_by"),
           "created_by_name": (prev.get("created_by_name")
                               or job.get("created_by_name"))}
    if status in ("finished", "failed", "interrupted", "cancelled"):
        rec["finished_at"] = prev.get("finished_at") or now
    elif prev.get("finished_at"):
        rec["finished_at"] = prev["finished_at"]
    rec.update(extra)
    store.put(api_id, "job", "job", rec)


def _resolve(run_id: str) -> str:
    """Map an API job id (or a raw internal run id) to the internal run id."""
    job = _JOBS.get(run_id)
    if job and job.get("internal"):
        return job["internal"]
    persisted = store.jobs().get(run_id)
    if persisted and persisted.get("run_id"):
        return persisted["run_id"]
    if store.get(run_id, "meta", "project") is not None:
        return run_id
    raise HTTPException(404, "run not found or not yet ingested")


def _tenancy_run_project(run_id: str) -> str | None:
    """Resolve any run reference (API id or internal id) to its project
    folder name for workspace access checks."""
    try:
        return _project_folder(_resolve(run_id))
    except HTTPException:
        return None


tenancy_access.set_run_project_resolver(_tenancy_run_project)


def _snapshot(run: str) -> dict:
    return {
        "run_id": run,
        "status": store.all_(run, "check_status"),
        "intake": store.get(run, "check_status", "intake"),
        "claims": len(store.all_(run, "claim")),
        "findings": len(store.all_(run, "finding")),
        "verdicts": {c: v["verdict"] for c, v in store.all_(run, "verdict").items()},
        "approval": store.get(run, "meta", "approval") or {"decision": "pending"},
        "agent_errors": store.all_(run, "agent_error"),
        "reliability": reliability.reliability_summary(run, store),
        "provider_circuit": store.get(run, "meta", "provider_circuit") or {},
        "offline": bool(store.get(run, "meta", "offline")),
        "runtime": store.get(run, "meta", "runtime") or {},
        "evidence_manifest": store.get(run, "meta", "evidence_manifest") or {},
    }


@app.post("/projects")
def create_project(p: ProjectIn, request: Request = None):
    _require(request, "projects.manage")
    name = "".join(ch for ch in p.name if ch.isalnum() or ch in "-_").strip("-_")
    if not name:
        raise HTTPException(400, "project name must contain letters or digits")
    d = config.PROJECTS / name
    if d.exists():
        raise HTTPException(409, f"project {name!r} already exists")
    module = (get_module(p.survey_module_id) if p.survey_module_id
              else get_module(DEFAULT_ID))
    if not module.enabled_for_new_projects:
        raise HTTPException(422, f"survey module {module.id} is a prototype "
                                 "and is not enabled on this server")
    d.mkdir(parents=True)
    meta = {"name": p.name, "lat": p.lat, "lon": p.lon,
            "jurisdiction": p.jurisdiction, "survey_type": module.survey_type,
            "survey_module_id": module.id,
            "timezone": p.timezone, "as_of": p.as_of or "",
            "required_seasons": p.required_seasons,
            "data_classification": p.data_classification}
    (d / "project.json").write_text(json.dumps(meta, indent=2))
    ws_id = _caller_workspace_id(_identity(request), p.workspace_id)
    tenancy_workspaces.assign_project(name, ws_id)
    return {"project": name, "dir": str(d), "workspace_id": ws_id}


def _project_dir_or_404(project: str) -> Path:
    try:
        return project_dir(project)
    except ValueError as e:
        raise HTTPException(404, str(e))


# Filenames that must never be stored as project evidence: the project
# inventory itself, runtime logs/databases, and VCS internals.
PROTECTED_UPLOAD_NAMES = {"project.json"}
PROTECTED_UPLOAD_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".log", ".pyc"}


def _reject(status: int, code: str, message: str):
    raise HTTPException(status, detail={"code": code, "message": message})


def _has_image_signature(suffix: str, data: bytes) -> bool:
    """Magic-byte check so a renamed non-image cannot pass as a photo."""
    if suffix in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix == ".tif" or suffix == ".tiff":
        return data[:4] in (b"II*\x00", b"MM\x00*")
    if suffix in (".heic", ".heif"):
        # HEIF/HEIC files are ISO-BMFF: bytes 4..8 are 'ftyp', brand at 8..12.
        return len(data) >= 12 and data[4:8] == b"ftyp" and \
            data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1",
                           b"msf1", b"heim", b"heis")
    return False


def _validate_upload(name: str, data: bytes, mode: str = "evidence") -> None:
    suffix = Path(name).suffix.lower()
    leaf = PurePosixPath(name).name.lower()
    if leaf in PROTECTED_UPLOAD_NAMES or suffix in PROTECTED_UPLOAD_SUFFIXES:
        _reject(400, "PROTECTED_FILE",
                f"{leaf!r} is a project/runtime file and cannot be stored "
                "as evidence.")
    if mode == "photos":
        if suffix not in IMAGE_SUFFIXES:
            _reject(400, "INVALID_PHOTO_TYPE",
                    "The photos folder accepts images only "
                    f"(JPG, JPEG, PNG, HEIC, TIF, TIFF); got "
                    f"{suffix or 'no extension'}.")
    elif mode == "evidence":
        if suffix not in EVIDENCE_SUFFIXES | IMAGE_SUFFIXES:
            _reject(400, "UNSUPPORTED_FILE_TYPE",
                    f"Unsupported evidence file {suffix or 'no extension'}; "
                    "allowed: PDF, DOCX, MD, TXT, CSV, GeoJSON, JSON and "
                    "photographs.")
    else:
        _reject(400, "INVALID_UPLOAD_MODE",
                "Upload mode must be 'evidence' or 'photos'.")
    if not data:
        _reject(400, "EMPTY_FILE", "File is empty.")
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        _reject(400, "INVALID_CONTENT", "File is not a PDF.")
    if suffix == ".docx" and not data.startswith(b"PK"):
        _reject(400, "INVALID_CONTENT",
                "File is not a DOCX (zip) container.")
    if suffix in (".geojson", ".json"):
        try:
            json.loads(data)
        except ValueError:
            _reject(400, "INVALID_CONTENT", "File is not valid JSON.")
    if suffix == ".csv":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            _reject(400, "INVALID_CONTENT", "CSV is not valid UTF-8.")
    if suffix in IMAGE_SUFFIXES and not _has_image_signature(suffix, data):
        _reject(422, "INVALID_IMAGE_CONTENT",
                f"File content does not look like a {suffix} image.")


@app.post("/projects/{project}/files")
async def upload_file(project: str, file: UploadFile = File(...),
                      upload_mode: str = Form("evidence"),
                      request: Request = None):
    _require(request, "projects.manage")
    if upload_mode not in UPLOAD_MODES:
        _reject(400, "INVALID_UPLOAD_MODE",
                "Upload mode must be 'evidence' or 'photos'.")
    d = _project_dir_or_404(project)
    raw = (file.filename or "").replace("\\", "/")
    parts = [p for p in PurePosixPath(raw).parts if p not in ("", "/")]
    if not parts or any(p in (".", "..") for p in parts):
        _reject(400, "BAD_FILENAME", "Bad filename.")
    # Hidden files and VCS/runtime directories never belong in evidence.
    if any(p.startswith(".") for p in parts[:-1]) or \
            parts[-1].startswith("."):
        _reject(400, "HIDDEN_FILE",
                "Hidden files and dot-directories cannot be uploaded.")
    rel = PurePosixPath(*parts)
    target = (d / rel).resolve()
    if d not in target.parents:
        _reject(400, "PATH_ESCAPE", "Path escapes the project folder.")
    if target.is_symlink():
        _reject(400, "SYMLINK", "Refusing to write through a symlink.")
    data = await file.read(config.MAX_FILE_BYTES + 1)
    if len(data) > config.MAX_FILE_BYTES:
        _reject(413, "FILE_TOO_LARGE",
                f"File exceeds the {config.MAX_FILE_BYTES // (1024 * 1024)} MB "
                "limit.")
    _validate_upload(rel.as_posix(), data, upload_mode)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Atomic create-or-fail: O_EXCL guarantees two concurrent uploads of the
    # same path cannot both write — exactly one wins, the other gets 409.
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        _reject(409, "ALREADY_EXISTS",
                f"{rel.as_posix()!r} already exists; existing evidence was "
                "preserved.")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    except BaseException:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    store.put(f"fileops:{project}", "file_audit", uuid.uuid4().hex,
              {"action": "upload", "path": rel.as_posix(),
               "bytes": len(data),
               "sha256": hashlib.sha256(data).hexdigest(),
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return {"stored": rel.as_posix(), "bytes": len(data),
            "mode": upload_mode}


class DeleteFileIn(BaseModel):
    path: str
    confirm: bool = False


@app.delete("/projects/{project}/files")
def delete_project_file(project: str, body: DeleteFileIn,
                        request: Request = None):
    _require(request, "projects.manage")
    """Remove a mistakenly uploaded evidence file.

    Requires explicit confirmation and appends an audit record so the
    deletion is traceable. Project metadata (project.json) and anything
    outside the project folder can never be deleted here.
    """
    if not body.confirm:
        _reject(400, "CONFIRMATION_REQUIRED",
                "Set confirm=true to delete a project file.")
    d = _project_dir_or_404(project)
    raw = body.path.replace("\\", "/")
    parts = [p for p in PurePosixPath(raw).parts if p not in ("", "/")]
    if not parts or any(p in (".", "..") for p in parts):
        _reject(400, "BAD_PATH", "Bad path.")
    if parts[-1] == "project.json":
        _reject(400, "PROTECTED_FILE",
                "project.json is project metadata and cannot be deleted.")
    target = (d / PurePosixPath(*parts)).resolve()
    if d not in target.parents and target != d:
        _reject(400, "PATH_ESCAPE", "Path escapes the project folder.")
    if not target.is_file() or target.is_symlink():
        _reject(404, "NOT_FOUND", f"{body.path!r} not found.")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    size = target.stat().st_size
    target.unlink()
    store.put(f"fileops:{project}", "file_audit", uuid.uuid4().hex,
              {"action": "delete", "path": PurePosixPath(*parts).as_posix(),
               "bytes": size, "sha256": digest,
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return {"deleted": PurePosixPath(*parts).as_posix()}


@app.get("/projects")
def list_projects(request: Request = None):
    _require(request, "projects.read")
    if not config.PROJECTS.is_dir():
        return []
    names = sorted(p.name for p in config.PROJECTS.iterdir()
                   if p.is_dir())
    visible = tenancy_access.visible_project_names(_identity(request))
    if visible is not None:
        names = [n for n in names if n in visible]
    return names


@app.get("/dashboard")
def get_dashboard(request: Request = None):
    """Read-only audit overview: project health, findings and recent runs.

    Aggregates stored records only — never starts audits, never calls the
    model and never mutates comparison state.
    """
    _require(request, "audits.read")
    from .dashboard import build_dashboard
    return build_dashboard(
        visible=tenancy_access.visible_project_names(_identity(request)))


@app.get("/reports")
def list_reports(request: Request = None, page: int = 1,
                 page_size: int = 25):
    """Paginated audit-report archive across all projects.

    Read-only aggregation of stored run records — powers the global
    Reports page. `page` is 1-based; `page_size` is clamped to 1–100.
    """
    _require(request, "reports.read")
    from .dashboard import build_reports
    return build_reports(
        page=page, page_size=page_size,
        visible=tenancy_access.visible_project_names(_identity(request)))


# ------------------------------------------------------- guided demo mode ----
# Synthetic demonstration projects. Provisioning copies a generated fixture
# into a unique demo_* folder; it never starts an audit and never touches
# non-demo projects.

class DemoProjectIn(BaseModel):
    scenario: str


@app.get("/demo/scenarios")
def demo_scenarios():
    """Static catalogue of provisionable synthetic demo scenarios."""
    from demo import provision
    return {"scenarios": provision.SCENARIO_CATALOGUE,
            "golden_path": provision.GOLDEN_PATH}


@app.get("/demo/preflight")
def demo_preflight():
    """Readiness checks for the golden-path demonstration (read-only)."""
    from demo import provision
    return provision.preflight()


@app.post("/demo/projects/{project}/reset")
def reset_demo_project(project: str, request: Request = None):
    """Delete a synthetic demo project. Refuses anything not marked as a
    server-provisioned synthetic demo."""
    _require(request, "projects.manage")
    _project_dir_or_404(project)
    from demo import provision
    try:
        return provision.reset_demo_project(project)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.post("/demo/projects")
def create_demo_project(body: DemoProjectIn, request: Request = None):
    """Provision a synthetic demo project. Creates files only — no audit."""
    _require(request, "projects.manage")
    from demo import provision
    try:
        result = provision.provision_demo_project(body.scenario)
    except ValueError as e:
        raise HTTPException(422, str(e))
    ws_id = _caller_workspace_id(_identity(request))
    tenancy_workspaces.assign_project(result["project"], ws_id)
    result["workspace_id"] = ws_id
    return result


@app.post("/demo/projects/{project}/correct")
def correct_demo_project(project: str, request: Request = None):
    """Apply the corrected evidence pack to a flawed synthetic demo.

    Restricted to projects carrying the server-managed demo markers and
    synthetic classification; real projects and other scenarios are
    rejected. Replaces only the generated evidence files — project.json
    and unrelated uploads are untouched.
    """
    _require(request, "projects.manage")
    _project_dir_or_404(project)
    from demo import provision
    try:
        return provision.apply_correction_pack(project)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/projects/{project}")
def project_meta(project: str, request: Request = None):
    _require(request, "projects.read")
    d = _project_dir_or_404(project)
    meta_path = d / "project.json"
    if not meta_path.is_file():
        raise HTTPException(404, "project.json missing")
    return json.loads(meta_path.read_text())


@app.get("/projects/{project}/readiness")
def project_readiness(project: str, request: Request = None):
    """Pre-audit evidence readiness: read-only inspection, no audit run."""
    _require(request, "projects.read")
    _project_dir_or_404(project)
    return inspect_project(project)


@app.put("/projects/{project}")
def update_project(project: str, p: ProjectIn, request: Request = None):
    """Update project metadata (project.json).

    The folder name is immutable — `name` here is the display name stored
    inside project.json. Validation matches project creation, and an audit
    record is appended so metadata changes are traceable.
    """
    _require(request, "projects.manage")
    d = _project_dir_or_404(project)
    meta_path = d / "project.json"
    if not meta_path.is_file():
        raise HTTPException(404, "project.json missing")
    before = json.loads(meta_path.read_text())
    if not isinstance(before, dict):
        before = {}
    # The survey method is fixed at creation: audit history depends on it.
    try:
        module = module_for_meta(before)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if p.survey_module_id and p.survey_module_id != module.id:
        raise HTTPException(409, "a project's survey module cannot change; "
                                 "create a new project for another method")
    # Start with existing metadata so server-managed fields survive edits.
    meta = dict(before)
    # Update only fields the project editor is permitted to change.
    meta.update({
        "name": p.name,
        "lat": p.lat,
        "lon": p.lon,
        "jurisdiction": p.jurisdiction,
        "survey_type": module.survey_type,
        "survey_module_id": module.id,
        "timezone": p.timezone,
        "as_of": p.as_of or "",
        "required_seasons": p.required_seasons,
        "data_classification": p.data_classification,
    })
    # Demo identity and synthetic classification are server-managed.
    if before.get("fieldproof_demo") is True:
        for key, value in before.items():
            if key == "fieldproof_demo" or key.startswith("demo_"):
                meta[key] = value
        meta["fieldproof_demo"] = True
        meta["data_classification"] = "synthetic"
    meta_path.write_text(json.dumps(meta, indent=2))
    store.put(f"fileops:{project}", "file_audit", uuid.uuid4().hex,
              {"action": "update_metadata", "before": before, "after": meta,
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return meta


@app.get("/projects/{project}/files")
def project_files(project: str, request: Request = None):
    """File inventory for a project folder (path, bytes, sha256, type)."""
    _require(request, "evidence.read")
    d = _project_dir_or_404(project)
    out = []
    for p in sorted(d.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        data = p.read_bytes()
        rel = p.relative_to(d).as_posix()
        out.append({"path": rel, "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "type": p.suffix.lower() or "file"})
    return out


def _run_entry(api_id: str, internal: str | None, rec: dict | None) -> dict:
    """One row of GET /projects/{project}/runs.

    `api_id` is the id clients must use for /runs/{id}/* endpoints (approval
    included); `internal` is the ADK run id behind it. Live in-memory state
    wins over the persisted record so a just-started or just-finished audit
    reports its real status.
    """
    status = (rec or {}).get("status") or "unknown"
    job = _JOBS.get(api_id)
    if job is not None:
        if job["done"].is_set():
            status = ("cancelled" if job.get("cancel_requested")
                      else "failed" if job["error"] else "finished")
        elif job["approval_wait"].is_set() and job["reply"] is None:
            status = "awaiting_approval"
        elif job.get("cancel_requested"):
            status = "cancelling"
        else:
            status = "running"
    created_at = (rec or {}).get("created_at")
    if created_at is None and internal:
        # Internal runs never started through the API have no job record;
        # fall back to the stored runtime start time.
        try:
            created_at = (store.get(internal, "meta", "runtime")
                          or {}).get("started_at")
        except Exception:
            created_at = None
    offline: bool | None = None
    if job is not None and "offline" in job:
        offline = bool(job.get("offline"))
    elif rec is not None:
        if "offline" in rec:
            offline = bool(rec.get("offline"))
        elif rec.get("mode") in ("offline", "live"):
            offline = rec.get("mode") == "offline"
    if offline is None and internal:
        try:
            stored_offline = store.get(internal, "meta", "offline")
            if stored_offline is not None:
                offline = bool(stored_offline)
        except Exception:
            pass
    mode = ("offline" if offline else "live") if offline is not None else None
    return {"api_run_id": api_id, "run_id": internal or "",
            "status": status, "created_at": created_at, "mode": mode}


@app.get("/projects/{project}/runs")
def project_runs(project: str, request: Request = None):
    """Audit runs for a project, oldest first.

    Returns API-addressable run references — never bare internal ADK run
    ids, which the approval endpoint cannot resolve. Internal runs that
    were never started through the API have no job record; their internal
    id is echoed as api_run_id so read-only endpoints keep working, but
    they cannot be monitored live or approved.
    """
    _require(request, "audits.read")
    _project_dir_or_404(project)
    internals = store.runs_for_project(project)
    jobs = store.jobs_for_project(project)
    by_internal = {rec["run_id"]: aid for aid, rec in jobs.items()
                   if rec.get("run_id")}
    out, seen = [], set()
    for internal in internals:
        aid = by_internal.get(internal)
        if aid is None:
            created_at = None
            try:
                created_at = (store.get(internal, "meta", "runtime")
                              or {}).get("started_at")
            except Exception:
                pass
            stored_offline = store.get(internal, "meta", "offline")
            mode = ("offline" if stored_offline else "live") if stored_offline is not None else None
            out.append({"api_run_id": internal, "run_id": internal,
                        "status": "finished", "created_at": created_at,
                        "mode": mode})
            continue
        seen.add(aid)
        out.append(_run_entry(aid, internal, jobs[aid]))
    # API jobs for this project not yet tied to an ingested run (e.g. an
    # audit still in its starting phase) sort last — they are the newest.
    for aid, rec in jobs.items():
        rid = rec.get("run_id")
        if aid in seen or (rid and rid in internals):
            continue
        out.append(_run_entry(aid, rid, rec))
    return out


def _make_decide(api_id: str, job: dict, project: str, offline: bool):
    """Blocking callback the workflow uses to wait for the human decision."""
    def decide(message: str, run_id: str | None = None):
        # The workflow hands us the EXACT internal run id at the approval
        # pause — no guessing via runs_for_project, which races on concurrent
        # audits of the same project.
        if run_id:
            job["internal"] = run_id
        elif not job.get("internal"):
            runs = store.runs_for_project(project)
            if runs:
                job["internal"] = runs[-1]
        if job.get("internal"):
            store.put(job["internal"], "job", api_id,
                      {"api_run_id": api_id, "project": project,
                       "status": "awaiting_approval"})
        job["approval_message"] = message
        job["approval_wait"].set()
        _persist(api_id, "awaiting_approval",
                 run_id=job.get("internal"),
                 approval_message=message,
                 **{k: job["pause"][k] for k in
                    ("session_id", "invocation_id", "interrupt_id")
                    if job.get("pause")})
        # Block until the API supplies the reviewer's reply (or 24h timeout).
        # A cancellation that lands in the narrow window before the approval
        # pause is honoured by ending the wait instead of hanging.
        deadline = time.time() + 24 * 3600
        while job["reply"] is None and not job.get("cancel_requested") \
                and time.time() < deadline:
            time.sleep(0.25)
        return job["reply"]
    return decide


def _capture_rulebook_snapshot(project: str) -> dict:
    """Freeze the deployed rulebook + verification state for a run.

    Stored as immutable run metadata so historical reports keep
    referring to the exact rules (and sign-off state) that were live
    when the audit started — later rulebook edits cannot rewrite them.
    """
    project_file = config.PROJECTS / project / "project.json"
    project_meta = json.loads(
        project_file.read_text(encoding="utf-8"))
    return rulebook_verification.build_rulebook_snapshot(project_meta)


def _make_on_run_created(api_id: str, job: dict, project: str):
    """Publish the internal run ID as soon as ingestion creates it.

    This lets the authenticated execution-observability endpoint expose live
    events while the audit is running, rather than waiting for approval.
    """
    def on_run_created(internal_run_id: str):
        job["internal"] = internal_run_id
        try:
            store.put(
                internal_run_id, "meta", "rulebook_snapshot",
                _capture_rulebook_snapshot(project))
        except Exception:
            # A snapshot failure must never abort the audit; the report
            # falls back to the not_snapshotted state.
            logger.exception(
                "rulebook snapshot capture failed for run %s",
                internal_run_id)
        store.put(internal_run_id, "job", api_id,
                  {"api_run_id": api_id, "project": project,
                   "status": "running"})
        if job.get("cancel_requested"):
            # Cancellation arrived before the run id existed — record it now
            # so the execution history still shows who stopped the audit.
            store.put(internal_run_id, "meta", "cancel", {
                "requested_by": job.get("cancelled_by"),
                "requested_at": _utcnow_iso(),
                "reason": "requested before run id was assigned"})
            observability.emit(
                internal_run_id, "cancellation_requested",
                actor_type="human",
                actor=job.get("cancelled_by") or "unknown",
                status="requested",
                details={"reason_code": "user_requested"})
        _persist(api_id, "running", run_id=internal_run_id)
    return on_run_created


def _make_on_pause(api_id: str, job: dict, project: str, offline: bool):
    def on_pause(info: dict):
        job["pause"] = info
        _persist(api_id, "awaiting_approval", run_id=info["run_id"],
                 approval_message=info.get("message"),
                 session_id=info["session_id"],
                 invocation_id=info.get("invocation_id"),
                 interrupt_id=info.get("interrupt_id"))
    return on_pause


def _record_readiness(job: dict) -> None:
    """Persist which evidence manifest the audit was started against, and
    whether readiness warnings were acknowledged — kept separate from the
    human approval decision."""
    r = job.get("readiness")
    internal = job.get("internal")
    if not r or not internal:
        return
    store.put(internal, "meta", "readiness",
              {"status": r["status"],
               "manifest_sha256": r["manifest_sha256"],
               "summary": r["summary"],
               "warnings_acknowledged": bool(job.get("acknowledge_warnings")),
               "checked_at": r["checked_at"]})


def _finish_job(api_id: str, job: dict, project: str):
    """Record the terminal state of a finished/failed/cancelled audit worker
    and release the project's active-job reservation."""
    internal = job.get("internal")
    if job.get("cancel_requested"):
        # Cancellation wins over whatever the worker surfaced — a cancelled
        # audit is never recorded as finished or failed.
        _persist(api_id, "cancelled", run_id=internal,
                 cancelled_by=job.get("cancelled_by"))
        if internal:
            store.put(internal, "job", api_id,
                      {"api_run_id": api_id, "project": project,
                       "status": "cancelled"})
    elif job["error"]:
        _persist(api_id, "failed", run_id=internal, error=job["error"])
    elif internal:
        _persist(api_id, "finished", run_id=internal,
                 decision=(job.get("result") or {}).get("decision")
                 if isinstance(job.get("result"), dict) else None)
    else:
        _persist(api_id, "finished")
    store.release_active_job(api_id)


def _require_auditable(
    project: str,
    acknowledged_manifest_sha256: str | None = None,
) -> dict:
    """Server-side readiness gate.

    Technical blockers always refuse audit start. A warning acknowledgement
    is valid only for the exact current evidence manifest — a previous
    acknowledgement cannot authorise changed evidence. Returns the
    readiness payload so the caller can record the manifest hash approved.
    """
    readiness = inspect_project(project)
    if readiness["status"] == "blocked":
        raise HTTPException(409, detail={
            "code": "READINESS_BLOCKED",
            "message": "Project evidence has technical blockers.",
            "readiness": readiness})
    if readiness["status"] == "ready_with_warnings":
        current_hash = readiness["manifest_sha256"]
        if (not acknowledged_manifest_sha256
                or acknowledged_manifest_sha256 != current_hash):
            raise HTTPException(409, detail={
                "code": "READINESS_ACK_REQUIRED",
                "reason": ("manifest_changed"
                           if acknowledged_manifest_sha256
                           else "acknowledgement_required"),
                "message": "Project evidence has readiness warnings that "
                           "must be acknowledged against the current "
                           "evidence manifest before starting an audit.",
                "readiness": readiness})
    return readiness


def _start_audit(
    project: str,
    offline: bool,
    model=None,
    acknowledged_manifest_sha256: str | None = None,
    actor: dict | None = None,
) -> str:
    readiness = _require_auditable(
        project,
        acknowledged_manifest_sha256,
    )
    warnings_acknowledged = (
        readiness["status"] == "ready_with_warnings"
    )
    # Live audits need a Gemini credential: the caller's personal BYOK key,
    # then the deployment key, then GOOGLE_API_KEY. Resolved before the
    # reservation so a missing key fails fast instead of mid-run.
    llm_key, key_source = None, "none"
    if not offline and (model is None or isinstance(model, str)):
        actor = actor or {}
        scopes = ([secret_store.user_scope(actor["user_id"])]
                  if actor.get("is_user") and actor.get("user_id")
                  else []) + [DEPLOYMENT_KEY_SCOPE]
        llm_key, key_source = secret_store.resolve_llm_key(*scopes)
        if not llm_key:
            raise HTTPException(409, detail={
                "code": "LLM_KEY_MISSING",
                "message": "No Gemini API key is configured. Add your own "
                           "key in Settings → AI provider key, or ask an "
                           "administrator to set the deployment key."})
    api_id = uuid.uuid4().hex[:8]
    # Atomic reservation: one active audit per project, enforced by a
    # PRIMARY KEY constraint in SQLite — safe under concurrent requests
    # and across restarts. The in-memory check in start_run() is only a
    # fast path; this is the real guard.
    if not store.claim_active_job(project, api_id):
        raise HTTPException(409, detail={
            "code": "AUDIT_ALREADY_RUNNING",
            "message": f"An audit for {project!r} is already running "
                       "or awaiting approval. Wait for it to finish "
                       "instead of starting another."})
    job = {"project": project, "internal": None, "done": threading.Event(),
           "result": None, "error": None, "approval_wait": threading.Event(),
           "reply": None, "model": model, "offline": offline, "pause": None,
           "approval_message": None, "readiness": readiness,
           "approval_lock": threading.Lock(),
           "cancel_event": threading.Event(), "cancel_requested": False,
           "cancelled_by": None,
           # Who started this audit — used for separation of duties: the
           # same authenticated user may not approve their own audit unless
           # FIELDPROOF_ALLOW_SELF_APPROVAL explicitly permits it.
           "created_by": (actor or {}).get("user_id"),
           "created_by_name": (actor or {}).get("full_name"),
           "acknowledge_warnings": warnings_acknowledged,
           "acknowledged_manifest_sha256": (
               acknowledged_manifest_sha256
               if warnings_acknowledged else None)}
    with _JOBS_LOCK:
        _JOBS[api_id] = job
    _persist(api_id, "starting",
             readiness_status=readiness["status"],
             readiness_manifest_sha256=readiness["manifest_sha256"],
             warnings_acknowledged=warnings_acknowledged,
             llm_key_source=key_source,
             created_by=(actor or {}).get("user_id"),
             acknowledged_manifest_sha256=(
                 acknowledged_manifest_sha256
                 if warnings_acknowledged else None))

    def work():
        try:
            result = asyncio.run(cli.audit(
                project, offline=offline, model=model,
                decide=_make_decide(api_id, job, project, offline),
                session_service=_session_service(),
                on_pause=_make_on_pause(api_id, job, project, offline),
                on_run_created=_make_on_run_created(api_id, job, project),
                cancel_event=job["cancel_event"], api_key=llm_key))
            job["result"] = result
            job["internal"] = result.get("run_id") if isinstance(result, dict) else None
            if job["internal"] is None:
                runs = store.runs_for_project(project)
                job["internal"] = runs[-1] if runs else None
            if job["internal"]:
                _record_readiness(job)
                store.put(job["internal"], "job", api_id,
                          {"api_run_id": api_id, "project": project,
                           "status": "finished",
                           "decision": (job["result"] or {}).get("decision")
                           if isinstance(job["result"], dict) else None})
        except Exception as e:  # surfaced via GET /runs/{id}
            job["error"] = str(e)
        finally:
            _finish_job(api_id, job, project)
            job["done"].set()

    threading.Thread(target=work, daemon=True).start()
    return api_id


def _resume_audit(api_id: str, rec: dict) -> None:
    """Rebuild the live job entry for a persisted awaiting-approval audit and
    spawn a worker that resumes its ADK session after a reply arrives."""
    info = {"session_id": rec.get("session_id"),
            "invocation_id": rec.get("invocation_id"),
            "interrupt_id": rec.get("interrupt_id"),
            "run_id": rec.get("run_id"),
            "message": rec.get("approval_message")}
    project = rec.get("project")
    if not all(info.get(k) for k in ("session_id", "interrupt_id", "run_id")):
        _persist(api_id, "interrupted", project=project,
                 run_id=rec.get("run_id"),
                 error="paused audit lacks session data; start a new audit")
        return
    # The pre-restart reservation for THIS job may still be held in
    # active_job — release it so the resume can reclaim the project's
    # single active slot. A reservation belonging to a different api_id
    # still makes claim_active_job fail below.
    store.release_active_job(api_id)
    # Re-reserve the project's active slot so a resumed audit cannot race a
    # newly started one.
    if not store.claim_active_job(project, api_id):
        _persist(api_id, "interrupted", project=project,
                 run_id=rec.get("run_id"),
                 error="another audit for this project became active; "
                       "start a new audit")
        return
    job = {"project": project, "internal": rec.get("run_id"),
           "done": threading.Event(), "result": None, "error": None,
           "approval_wait": threading.Event(), "reply": None,
           "model": rec.get("model"), "offline": rec.get("offline", False),
           "pause": info, "approval_message": rec.get("approval_message"),
           "approval_lock": threading.Lock(),
           "cancel_event": threading.Event(), "cancel_requested": False,
           "cancelled_by": None,
           "created_by": rec.get("created_by"),
           "created_by_name": rec.get("created_by_name")}
    job["approval_wait"].set()
    with _JOBS_LOCK:
        _JOBS[api_id] = job
    _persist(api_id, "awaiting_approval", run_id=rec.get("run_id"),
             approval_message=rec.get("approval_message"),
             session_id=info["session_id"],
             invocation_id=info.get("invocation_id"),
             interrupt_id=info.get("interrupt_id"))

    def work():
        try:
            result = asyncio.run(cli.resume(
                info, decide=_make_decide(api_id, job, project,
                                          job["offline"]),
                session_service=_session_service(),
                offline=job["offline"], model=job.get("model")))
            job["result"] = result
            if isinstance(result, dict) and result.get("run_id"):
                job["internal"] = result["run_id"]
            if job["internal"]:
                store.put(job["internal"], "job", api_id,
                          {"api_run_id": api_id, "project": project,
                           "status": "finished",
                           "decision": (job["result"] or {}).get("decision")
                           if isinstance(job["result"], dict) else None})
        except Exception as e:
            job["error"] = str(e)
        finally:
            _finish_job(api_id, job, project)
            job["done"].set()

    threading.Thread(target=work, daemon=True).start()


def _recover_jobs() -> None:
    """Startup recovery: resume paused audits; mark the rest interrupted."""
    try:
        persisted = store.jobs()
    except Exception:
        return
    for api_id, rec in persisted.items():
        status = rec.get("status")
        if status not in LIVE_STATUSES:
            continue
        if api_id in _JOBS:
            continue
        if status == "cancelling":
            # The worker is gone; the cancellation intent was already
            # recorded, so settle the job as cancelled and free the project.
            store.release_active_job(api_id)
            _persist(api_id, "cancelled", project=rec.get("project"),
                     run_id=rec.get("run_id"),
                     error="server restarted during cancellation; "
                           "the audit was stopped")
            continue
        if status == "awaiting_approval":
            try:
                _resume_audit(api_id, rec)
                continue
            except Exception:
                pass
        _persist(api_id, "interrupted", project=rec.get("project"),
                 run_id=rec.get("run_id"),
                 error="server restarted while the audit was running; "
                       "start a new audit or re-audit the project")


@app.post("/projects/{project}/runs")
def start_run(project: str, offline: bool = False,
              acknowledged_manifest_sha256: str | None = None,
              request: Request = None,
              idempotency_key: str | None = Header(default=None)):
    _require(request, "audits.run")
    _project_dir_or_404(project)
    if idempotency_key:
        prior = store.get(f"idem:{project}", "idempotency", idempotency_key)
        if prior:
            return prior["response"]
    with _JOBS_LOCK:
        for j in _JOBS.values():
            if j["project"] == project and not j["done"].is_set():
                raise HTTPException(409, detail={
                    "code": "AUDIT_ALREADY_RUNNING",
                    "message": f"An audit for {project!r} is already running "
                               "or awaiting approval. Wait for it to finish "
                               "instead of starting another."})
    try:
        api_id = _start_audit(
            project, offline,
            acknowledged_manifest_sha256=acknowledged_manifest_sha256,
            actor=_identity(request))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"failed to start audit: {e}")
    response = {"run_id": api_id}
    if idempotency_key:
        store.put(f"idem:{project}", "idempotency", idempotency_key,
                  {"response": response})
    return response


@app.get("/runs/{run_id}")
def run_status(run_id: str, request: Request = None):
    _require(request, "audits.read")
    job = _JOBS.get(run_id)
    if job:
        internal = job.get("internal")
        out = {"api_run_id": run_id, "project": job["project"],
               "finished": job["done"].is_set(), "error": job["error"],
               "awaiting_approval": job["approval_wait"].is_set() and job["reply"] is None,
               "approval_message": job.get("approval_message"),
               "cancel_requested": bool(job.get("cancel_requested")),
               "offline": bool(job.get("offline"))}
        if job.get("cancel_requested") and job["done"].is_set():
            out["job_status"] = "cancelled"
        elif job.get("cancel_requested"):
            out["job_status"] = "cancelling"
        if internal:
            out.update(_snapshot(internal))
            out["run_id"] = internal
            out["offline"] = bool(job.get("offline")) or bool(out.get("offline"))
        return out
    persisted = store.jobs().get(run_id)
    if persisted:
        internal = persisted.get("run_id")
        status = persisted.get("status")
        out = {"api_run_id": run_id, "project": persisted.get("project"),
               "finished": status not in LIVE_STATUSES,
               "job_status": status,
               "error": persisted.get("error"),
               "awaiting_approval": status == "awaiting_approval",
               "approval_message": persisted.get("approval_message"),
               "cancel_requested": status in ("cancelling", "cancelled"),
               "offline": bool(persisted.get("offline"))
                          or persisted.get("mode") == "offline"}
        if internal and store.get(internal, "meta", "project") is not None:
            out.update(_snapshot(internal))
            out["run_id"] = internal
            out["offline"] = bool(persisted.get("offline")) \
                or persisted.get("mode") == "offline" \
                or bool(out.get("offline"))
        return out
    run = _resolve(run_id)
    return {"run_id": run, "finished": True, **_snapshot(run)}


@app.get("/runs/{run_id}/execution")
def run_execution(run_id: str, request: Request = None, limit: int = 2000):
    """Read the append-only execution trace for an audit run.

    The API run ID is resolved to the internal ADK run ID. The endpoint is
    read-only and uses the same audits.read permission as other run details.
    """
    _require(request, "audits.read")
    if limit < 1 or limit > 5000:
        raise HTTPException(400, "limit must be between 1 and 5000")
    internal = _resolve(run_id)
    payload = observability.execution_payload(internal, limit=limit)
    payload["api_run_id"] = run_id
    live_job = _JOBS.get(run_id)
    persisted_job = store.jobs().get(run_id) or {}
    if live_job:
        if live_job.get("approval_wait") and live_job["approval_wait"].is_set() \
                and live_job.get("reply") is None:
            job_status = "awaiting_approval"
        elif live_job.get("done") and live_job["done"].is_set():
            job_status = ("cancelled" if live_job.get("cancel_requested")
                          else "finished")
        elif live_job.get("cancel_requested"):
            job_status = "cancelling"
        else:
            job_status = "running"
    else:
        job_status = persisted_job.get("status", "unknown")
    payload["job_status"] = job_status
    return payload


@app.get("/runs/{run_id}/map")
def run_map(run_id: str, request: Request = None):
    """Run-scoped geographic evidence for the Evidence Map page.

    Read-only: assembles the ingested snapshot (meta.geo, observations,
    findings) into GeoJSON FeatureCollections. Never reads live project
    files, so historical runs keep showing the evidence they assessed.
    """
    _require(request, "audits.read")
    run = _resolve(run_id)
    precise = _precise_allowed(request)
    if precise:
        _audit_sensitive_access(run, "precise_map_access", request)
    from . import mapdata
    return mapdata.map_payload(run, precise_locations=precise)


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str, request: Request = None):
    """Evidence traceability graph for the run snapshot.

    Nodes are every citable artefact (files, pages, records, geo layers and
    features, claims, findings, challenges, reviews, actions); links are the
    citations between them. Read-only.
    """
    _require(request, "audits.read")
    run = _resolve(run_id)
    precise = _precise_allowed(request)
    if precise:
        _audit_sensitive_access(run, "precise_trace_access", request)
    from . import trace
    return trace.build_trace(run, precise_locations=precise)


def _enrich_finding(f: dict) -> dict:
    """Fill rule_title for findings stored before titles existed."""
    if f.get("rule_title"):
        return f
    from . import checks
    title = checks.rule_title(f.get("rule", ""))
    return {**f, "rule_title": title} if title else f


@app.get("/survey-modules")
def survey_modules(request: Request = None):
    _require(request, "projects.read")
    return [serialize(m) for m in list_modules()]


@app.get("/survey-modules/{module_id}")
def survey_module(module_id: str, request: Request = None):
    _require(request, "projects.read")
    try:
        return serialize(get_module(module_id))
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/survey-modules/{module_id}/template")
def survey_module_template(module_id: str, request: Request = None):
    """Evidence templates: canonical CSV headers per required/optional table.

    Headers are the canonical column names the ingest aliases accept; common
    variants (visit_id, surveyor_id, ...) are also accepted. Templates carry
    no example data and assert no methodological requirements.
    """
    _require(request, "projects.read")
    try:
        module = get_module(module_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    tables = []
    for spec in module.tables:
        aliases = dict(spec.aliases or {})
        columns = {}
        for canon in sorted(set(spec.required) | set(aliases)):
            accepted = list(aliases.get(canon) or (canon,))
            columns[canon] = accepted
        preferred = [next(iter(aliases.get(c, (c,)))) for c in columns]
        tables.append({
            "kind": spec.kind,
            "filename": spec.filename,
            "optional": spec.optional,
            "required_columns": sorted(spec.required),
            "columns": columns,
            "headers": preferred,
            "csv_header_line": ",".join(preferred),
        })
    return {
        "module_id": module.id,
        "display_name": module.display_name,
        "validation_status": module.validation_status,
        "geo_layers": [f"{n}.geojson" for n in module.geo_layers],
        "tables": tables,
        "note": "Header templates only. No ecological thresholds are "
                "implied; protocol conditions remain subject to ecologist "
                "review.",
    }


@app.get("/glossary")
def glossary():
    """Professional terminology used across findings, reviews and reports."""
    from . import glossary as glossary_mod
    return {"terms": glossary_mod.as_list()}


@app.get("/methodology")
def methodology(request: Request = None, module_id: str = DEFAULT_ID):
    """Assessment scope, rulebook verification status and limitations.

    Shown persistently in the UI and mirrored in exported reports so the
    product is never positioned as a certified ecological assessment.
    """
    _require(request, "audits.read")
    try:
        rb = load_rulebook(module_id)
        path = rulebook_path(module_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    meta = rb.get("meta", {}) if isinstance(rb, dict) else {}
    guidance = meta.get("guidance", {}) or {}
    verification = (
        rulebook_verification.verification_summary(path)
    )
    return {
        "name": meta.get("name", "FieldProof rulebook"),
        "jurisdiction": meta.get("jurisdiction", ""),
        "survey_type": meta.get("survey_type", ""),
        "product_role": meta.get("product_role", "evidence_audit"),
        "verification": verification,
        "verification_status": verification["status"],
        "professionally_verified": verification["verified"],
        "guidance": {
            "organization": guidance.get("organization", ""),
            "document": guidance.get("document", ""),
            "edition": guidance.get("edition", ""),
            "amendment_date": guidance.get("amendment_date", ""),
        },
        "limitation": (
            "FieldProof provides evidence auditing and decision support. "
            + ("Its rulebook has not yet received documented professional "
               "ecologist sign-off and the system does not issue regulatory "
               "certification." if not verification["verified"] else
               "The system does not issue regulatory certification.")),
    }


class RulebookVerificationIn(BaseModel):
    """Administrator-recorded professional sign-off details.

    ``rulebook_sha256`` and ``recorded_by`` are never client-supplied:
    the server hashes the deployed rulebook itself and takes the
    recorder's identity from the authenticated session.
    """
    reviewer_name: str = ""
    professional_registration: str = ""
    verified_at: str = ""
    signoff_ref: str = ""
    review_decision: str = "approved"


@app.get("/rulebooks/{module_id}/verification")
def rulebook_verification_status(module_id: str,
                                 request: Request = None):
    """Current sidecar-backed verification state for a rulebook."""
    _require(request, "audits.read")
    try:
        path = rulebook_path(module_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return rulebook_verification.verification_summary(path)


@app.post("/rulebooks/{module_id}/verification")
def record_rulebook_verification(module_id: str,
                                 body: RulebookVerificationIn,
                                 request: Request = None):
    """Record a professional ecologist's sign-off for a rulebook.

    Administrator-only (``rulebooks.verify`` — never granted to the
    shared service identity). The rulebook YAML must already declare
    ``meta.verification_status: verified``; this endpoint attaches the
    signed-review evidence to that exact file hash.
    """
    ident = _require(request, "rulebooks.verify")
    if not (ident.get("is_user")
            and ident.get("role") == "administrator"):
        raise HTTPException(
            403, "rulebook verification must be recorded by an "
                 "authenticated administrator")
    try:
        path = rulebook_path(module_id)
    except ValueError as e:
        raise HTTPException(404, str(e))

    import yaml
    try:
        meta = (yaml.safe_load(path.read_text(encoding="utf-8"))
                or {}).get("meta") or {}
    except Exception as e:
        raise HTTPException(422, f"rulebook unreadable: {e}")
    if meta.get("verification_status") != "verified":
        raise HTTPException(
            409, "the rulebook YAML must be explicitly approved "
                 "(meta.verification_status: verified) before a "
                 "sign-off record can be attached")

    record = {
        "reviewer_name": body.reviewer_name.strip(),
        "professional_registration":
            body.professional_registration.strip(),
        "verified_at": body.verified_at.strip(),
        "rulebook_sha256": rulebook_verification.rulebook_sha256(path),
        "signoff_ref": body.signoff_ref.strip(),
        "recorded_by": ident.get("user_id", ""),
        "review_decision": body.review_decision.strip(),
    }
    problems = rulebook_verification.verification_problems(
        path, record=record, enforce_admin=True)
    if problems:
        raise HTTPException(
            422, detail={
                "code": "SIGNOFF_INVALID",
                "message": "The sign-off record is incomplete or invalid.",
                "problems": problems})
    rulebook_verification.write_signoff(path, record)
    return rulebook_verification.verification_summary(path)


@app.get("/runs/{run_id}/findings")
def run_findings(run_id: str, request: Request = None):
    _require(request, "audits.read")
    return [_enrich_finding(f)
            for f in store.all_(_resolve(run_id), "finding").values()]


@app.get("/runs/{run_id}/claims")
def run_claims(run_id: str, request: Request = None):
    _require(request, "audits.read")
    run = _resolve(run_id)
    verdicts = store.all_(run, "verdict")
    return [{"claim": c, "verdict": verdicts.get(cid, {})}
            for cid, c in store.all_(run, "claim").items()]


@app.get("/runs/{run_id}/claims/{claim_id}/history")
def claim_deliberation_history(run_id: str, claim_id: str,
                               request: Request = None):
    """Return one claim's append-only AI deliberation and evidence lineage.

    Claim history is readable with audits.read. Reviewer notes, evidence
    requests and human remediation notes are independently filtered by their
    established permissions. Original evidence content remains behind the
    evidence.read endpoint and is fetched lazily by EvidenceReference.
    """
    identity = _require(request, "audits.read")
    run = _resolve(run_id)
    from . import deliberation
    result = deliberation.build_history(run, claim_id)
    if result is None:
        raise HTTPException(404, "claim not found in this audit run")

    def permitted(permission: str) -> bool:
        try:
            authn.require_permission(identity, permission)
            return True
        except HTTPException as exc:
            if exc.status_code == 403:
                return False
            raise

    review_access = permitted("findings.review")
    request_access = permitted("evidence.request")
    remediation_access = permitted("remediation.update")
    result["human_review_access"] = review_access
    result["evidence_request_access"] = request_access
    result["remediation_access"] = remediation_access
    precise_access = _precise_allowed(request)
    if precise_access:
        _audit_sensitive_access(
            run, "claim_deliberation_precise_access", request,
            claim_id=claim_id)

    # Protect precise ecological locations that may appear inside free text,
    # not just in structured coordinate fields. Apply the same treatment to
    # all narrative records returned by this endpoint.
    if not precise_access:
        def redact_fields(items, fields):
            for item in items or []:
                for key in fields:
                    if isinstance(item.get(key), str):
                        item[key] = geo_privacy.redact_text(item[key])

        redact_fields([result.get("claim", {})], ("quote", "source_locator"))
        redact_fields([result.get("current_verdict", {})],
                      ("reasoning", "safer_wording"))
        redact_fields(result.get("revisions"),
                      ("proposed_reasoning", "final_reasoning", "safer_wording"))
        redact_fields(result.get("adversarial_events"), ("question", "challenge_reason"))
        redact_fields(result.get("legacy_challenges"), ("question", "challenge_reason"))
        redact_fields(result.get("human_reviews"), ("rationale",))
        redact_fields(result.get("evidence_requests"),
                      ("description", "requested_item", "instructions", "fulfil_note"))
        redact_fields(result.get("evidence_request_events"), ("note",))
        redact_fields(result.get("remediation_events"), ("note",))
        redact_fields(result.get("related_findings"),
                      ("subject", "message", "description", "recommendation"))
        redact_fields(result.get("remediation_actions"), ("description",))
        for action in result.get("remediation_actions", []):
            tracking = action.get("tracking") or {}
            if isinstance(tracking.get("note"), str):
                tracking["note"] = geo_privacy.redact_text(tracking["note"])
        for event in result.get("timeline", []):
            redact_fields([event], ("reasoning", "question", "rationale", "note"))

    # Apply permissions to each category independently. Project managers can
    # see their evidence-request/remediation workflow without gaining access
    # to credential-gated ecologist review notes. Auditors see only AI history.
    if not review_access:
        result["human_reviews"] = []
        result["timeline"] = [
            item for item in result.get("timeline", [])
            if item.get("event_type") != "human_review"
        ]
    if not request_access:
        result["evidence_requests"] = []
        result["evidence_request_events"] = []
        result["timeline"] = [
            item for item in result.get("timeline", [])
            if item.get("event_type") != "evidence_request"
        ]
    if not remediation_access:
        result["remediation_events"] = []
        for action in result.get("remediation_actions", []):
            action.pop("tracking", None)
        result["timeline"] = [
            item for item in result.get("timeline", [])
            if item.get("event_type") != "remediation_progress"
        ]

    hidden_relationships = set()
    if not review_access:
        hidden_relationships.add("human_review")
    if not request_access:
        hidden_relationships.update(("evidence_request_fulfilment",
                                     "evidence_request_event"))
    if not remediation_access:
        hidden_relationships.add("human_remediation_progress")
    if hidden_relationships:
        for reference in result.get("evidence_lineage", []):
            reference["relationships"] = [
                rel for rel in reference.get("relationships", [])
                if rel not in hidden_relationships
            ]
        result["evidence_lineage"] = [
            item for item in result.get("evidence_lineage", [])
            if item["relationships"]
        ]
    return result


@app.get("/runs/{run_id}/actions")
def run_actions(run_id: str, request: Request = None):
    """Remediation actions plus the latest HUMAN progress record.

    `status` remains the AI proposal (always 'proposed' for generated
    actions); `tracking_status` is the reviewer-recorded progress
    (proposed / in_progress / awaiting_reaudit). Only a re-audit
    comparison can resolve a finding — there is no manual 'verified'.
    """
    _require(request, "audits.read")
    run = _resolve(run_id)
    actions = store.all_(run, "action")
    tracking = store.all_(run, "action_status_latest")
    return [
        {
            **action,
            "tracking_status": (
                tracking.get(finding_id) or {}
            ).get("status", "proposed"),
            "tracking_reviewer": (
                tracking.get(finding_id) or {}
            ).get("reviewer"),
            "tracking_note": (
                tracking.get(finding_id) or {}
            ).get("note"),
            "tracking_timestamp": (
                tracking.get(finding_id) or {}
            ).get("timestamp"),
            "tracking_evidence_ids": (
                tracking.get(finding_id) or {}
            ).get("evidence_ids") or [],
        }
        for finding_id, action in actions.items()
    ]


@app.post("/runs/{run_id}/actions/{finding_id}/status")
def update_action_status(run_id: str, finding_id: str,
                         body: ActionStatusIn, request: Request):
    """Record human remediation progress for an action (append-only).

    The original AI action is never modified; each update appends an
    'action_status_event' and refreshes 'action_status_latest'. Requires
    explicit acknowledgement and resolvable evidence IDs. Reviewer identity
    is taken from the authenticated session when one is present.

    This is operational remediation tracking, not an ecological finding
    decision — it requires remediation.update (project managers and
    reviewers), not the credential-gated findings.review.
    """
    authn.require_permission(_identity(request), "remediation.update")
    actor = _actor_fields(request, body.reviewer)
    run = _resolve(run_id)
    action = store.get(run, "action", finding_id)
    if action is None:
        raise HTTPException(404, "remediation action not found")
    related_finding = store.get(run, "finding", finding_id) or {}
    claim_ids = list(related_finding.get("claim_ids") or [])
    if related_finding.get("claim_id"):
        claim_ids.append(related_finding["claim_id"])
    claim_ids = sorted(set(claim_ids))
    claim_id = claim_ids[0] if len(claim_ids) == 1 else None
    if not body.acknowledge:
        raise HTTPException(
            400,
            "remediation progress acknowledgement is required")
    project = _project_folder(run)
    previous = store.previous_run(project, run) if project else None
    bad = _evidence_ok(run, previous, body.evidence_ids)
    if bad:
        raise HTTPException(
            400,
            f"evidence IDs do not resolve: {', '.join(bad)}")
    now = _utcnow()
    event = {
        "event_id": uuid.uuid4().hex,
        "finding_id": finding_id,
        "claim_id": claim_id,
        "claim_ids": claim_ids,
        "run_id": run,
        "status": body.status,
        "reviewer": actor["reviewer"],
        "declared_role": actor["declared_role"],
        "actor_id": actor["actor_id"],
        "actor_role": actor["actor_role"],
        "credentials_status": actor["credentials_status"],
        "note": body.note,
        "evidence_ids": list(body.evidence_ids),
        "timestamp": now,
        "evidence_manifest_sha256": _manifest_sha(run),
    }
    store.put(run, "action_status_event", event["event_id"], event)
    store.put(run, "action_status_latest", finding_id, {
        "finding_id": finding_id,
        "claim_id": claim_id,
        "claim_ids": claim_ids,
        "run_id": run,
        "status": body.status,
        "reviewer": actor["reviewer"],
        "declared_role": actor["declared_role"],
        "actor_id": actor["actor_id"],
        "note": body.note,
        "evidence_ids": list(body.evidence_ids),
        "timestamp": now,
        "event_id": event["event_id"],
    })
    observability.emit(
        run, "human_remediation_progress", actor_type="human",
        actor=actor["reviewer"], status=body.status,
        details={"finding_id": finding_id, "actor_id": actor["actor_id"],
                 "actor_role": actor["actor_role"],
                 "evidence_ids": list(body.evidence_ids)})
    return {"event": event}


@app.get("/runs/{run_id}/challenges")
def run_challenges(run_id: str, request: Request = None):
    _require(request, "audits.read")
    run = _resolve(run_id)
    return {"challenges": list(store.all_(run, "challenge").values()),
            "reviews": list(store.all_(run, "review").values()),
            "review_status": store.all_(run, "review_status")}


@app.get("/runs/{run_id}/evidence/{evidence_id}")
def run_evidence(run_id: str, evidence_id: str, request: Request = None):
    """Retrieve a single evidence record for the frontend evidence viewer."""
    _require(request, "evidence.read")
    run = _resolve(run_id)
    doc = store.lookup(run, evidence_id)
    if doc is None:
        raise HTTPException(404, f"evidence {evidence_id!r} not found")
    if _precise_allowed(request):
        # The unredacted record carries precise ecological coordinates —
        # record the sensitive read like map/trace/source accesses do.
        _audit_sensitive_access(run, "precise_evidence_access", request,
                                evidence_id=evidence_id)
    else:
        doc = geo_privacy.redact(doc)
    return doc


def _snapshot_root(run: str):
    """(root Path, manifest files dict) for a run's immutable evidence
    snapshot, or raise 404/409 when absent or unverifiable."""
    snap = store.get(run, "meta", "evidence_snapshot")
    if not snap:
        raise HTTPException(
            404, "no evidence snapshot recorded for this run "
                 "(it may predate snapshot support)")
    rel_dir = str(snap.get("relative_dir") or "")
    root = (config.OUTPUT / rel_dir).resolve() if rel_dir else None
    out_root = config.OUTPUT.resolve()
    if root is None or out_root not in root.parents or not root.is_dir():
        raise HTTPException(404, "evidence snapshot not found")
    man = store.get(run, "meta", "evidence_manifest") or {}
    return root, man.get("files") or {}


_SOURCE_MEDIA_TYPES = {
    ".pdf": "application/pdf", ".csv": "text/csv",
    ".json": "application/json", ".geojson": "application/geo+json",
    ".md": "text/markdown", ".txt": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument."
             "wordprocessingml.document",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".heic": "image/heic", ".tif": "image/tiff", ".tiff": "image/tiff",
}


@app.get("/runs/{run_id}/source/{file_path:path}")
def run_source_file(run_id: str, file_path: str, request: Request,
                    row: int | None = None):
    """Serve an original evidence file from the run's immutable snapshot.

    The file is served from the snapshot captured at ingestion — never the
    mutable live project folder — after verifying its SHA-256 against the
    run's evidence manifest. Path traversal is rejected and every response
    carries provenance headers. `?row=N` returns a single CSV row or text
    line as JSON for inline previews.
    """
    authn.require_permission(_identity(request), "evidence.read")
    run = _resolve(run_id)
    root, expected = _snapshot_root(run)

    rel = PurePosixPath(file_path.replace("\\", "/"))
    parts = [p for p in rel.parts if p not in ("", "/")]
    if not parts or any(p in (".", "..") for p in parts):
        raise HTTPException(400, "bad path")
    rel_posix = rel.as_posix()
    target = (root / rel_posix).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise HTTPException(400, "path escapes the evidence snapshot")
    if target.is_symlink() or not target.is_file():
        raise HTTPException(404, "file not in evidence snapshot")

    entry = expected.get(rel_posix)
    if entry is None:
        raise HTTPException(404, "file is not part of this run's evidence "
                                 "manifest")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    integrity = digest == entry.get("sha256")
    if not integrity:
        raise HTTPException(
            409, "evidence snapshot failed integrity verification "
                 f"for {rel_posix!r}")

    suffix = target.suffix.lower()
    # Coordinate-bearing source files (observation CSVs, GeoJSON exports,
    # coordinate tables) require evidence.precise_locations in addition to
    # evidence.read — a read-only auditor must not pull raw coordinates
    # out of the snapshot.
    has_coords = geo_privacy.file_may_contain_coordinates(target, suffix)
    if has_coords:
        if not _precise_allowed(request):
            _audit_sensitive_access(run, "coordinate_source_denied",
                                    request, file=rel_posix)
            raise HTTPException(
                403, "this evidence file contains precise ecological "
                     "coordinates; your role does not permit access to "
                     "precise observation locations")
        _audit_sensitive_access(run, "coordinate_source_access",
                                request, file=rel_posix)
    headers = {
        "X-FieldProof-Run-Id": run,
        "X-FieldProof-File": rel_posix,
        "X-FieldProof-Sha256": digest,
        "X-FieldProof-Integrity": "verified",
        "X-FieldProof-Bytes": str(target.stat().st_size),
    }

    if row is not None:
        return _source_row_preview(target, suffix, row, headers)

    return FileResponse(
        target,
        media_type=_SOURCE_MEDIA_TYPES.get(suffix, "application/octet-stream"),
        filename=target.name, headers=headers)


def _source_row_preview(target: Path, suffix: str, row: int, headers: dict):
    """Single-record preview for CSV rows / text lines."""
    if row < 1:
        raise HTTPException(400, "row must be >= 1")
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except Exception:
        raise HTTPException(422, "file is not readable as text")
    lines = text.splitlines()
    if suffix == ".csv":
        import csv
        import io
        rows = list(csv.reader(io.StringIO(text)))
        if row > len(rows):
            raise HTTPException(404, f"row {row} out of range "
                                     f"({len(rows)} rows)")
        header = rows[0] if rows else []
        record = rows[row - 1] if row > 1 else header
        # row=1 returns the header; data rows are row>=2 (1-based data row
        # N maps to CSV line N+1).
        return JSONResponse({
            "file": target.name, "row": row,
            "header": header,
            "fields": dict(zip(header, record)) if header else {},
            "raw": record,
        }, headers=headers)
    if row > len(lines):
        raise HTTPException(404, f"line {row} out of range "
                                 f"({len(lines)} lines)")
    return JSONResponse({"file": target.name, "line": row,
                         "text": lines[row - 1]}, headers=headers)


@app.post("/runs/{run_id}/approval")
def submit_approval(run_id: str, body: ApprovalIn,
                    request: Request = None,
                    idempotency_key: str | None = Header(default=None)):
    decision = body.decision.strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'")
    if not body.acknowledge:
        raise HTTPException(
            400, "approval acknowledgement is required — confirm you "
                 "have reviewed the evidence and understand this is an "
                 "evidence review, not a scientific certification")
    # Final approval requires the audits.approve permission plus verified
    # professional credentials for authenticated users; the shared service
    # key can never approve an audit.
    _require(request, "audits.approve")
    # Approver identity comes from the authenticated session when present;
    # client-supplied names are only a fallback for service/dev callers.
    actor = _actor_fields(request, body.reviewer)
    reviewer = actor["reviewer"]
    api_id = run_id
    job = _JOBS.get(run_id)
    if not job:
        # Tolerate a bare internal ADK run id (e.g. stored by an older
        # client): find the API job that owns it.
        for aid, j in _JOBS.items():
            if j.get("internal") == run_id:
                api_id, job = aid, j
                break
        if not job:
            for aid, rec in store.jobs().items():
                if rec.get("run_id") == run_id:
                    api_id = aid
                    if rec.get("status") == "awaiting_approval":
                        _resume_audit(aid, rec)
                        job = _JOBS.get(aid)
                    break
    if not job:
        # A persisted awaiting-approval job whose resume worker has not been
        # rebuilt yet (e.g. approval arrived between restart and recovery).
        rec = store.jobs().get(api_id)
        if rec and rec.get("status") == "awaiting_approval":
            _resume_audit(api_id, rec)
            job = _JOBS.get(api_id)
        if not job:
            raise HTTPException(404, "no live run; approvals must be submitted while the "
                                     "audit is paused at the human-review step")
    # Separation of duties: an authenticated user may not approve an audit
    # they started themselves unless the deployment explicitly allows it —
    # and then the approval is flagged as a recorded exception.
    creator = job.get("created_by")
    self_approval = bool(
        creator and _identity(request).get("is_user")
        and _identity(request).get("user_id") == creator)
    if self_approval and not config.ALLOW_SELF_APPROVAL:
        raise HTTPException(
            403, "separation of duties: the user who started this audit "
                 "cannot approve it; ask a different reviewer")
    # When the deployment requires professionally verified methodology,
    # final approval is refused unless the rulebook snapshot captured at
    # run start carries a complete sign-off. Reject stays available.
    if (decision == "approve"
            and config.REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL):
        internal_run = job.get("internal")
        snapshot = (
            store.get(internal_run, "meta", "rulebook_snapshot")
            if internal_run else None
        )
        verification = (
            snapshot.get("verification", {}) if snapshot else {}
        )
        if verification.get("verified") is not True:
            raise HTTPException(
                409, detail={
                    "code": "RULEBOOK_NOT_VERIFIED",
                    "message": (
                        "Final approval is blocked because the "
                        "audit's rulebook has not completed "
                        "professional verification."),
                    "verification": verification,
                })
    # Atomic check-and-set under the job's lock: two simultaneous approval
    # submissions can never both be accepted.
    lock = job.get("approval_lock") or threading.Lock()
    with lock:
        if job["reply"] is not None:
            raise HTTPException(409, "approval already submitted for this run")
        if not job["approval_wait"].is_set():
            raise HTTPException(409, "audit is not waiting for approval")
        job["reply"] = {"decision": decision, "reviewer": reviewer,
                        "comment": body.comment, "acknowledge": body.acknowledge,
                        "actor_id": actor["actor_id"],
                        "actor_role": actor["actor_role"],
                        "credentials_status": actor["credentials_status"],
                        "self_approval_exception": self_approval}
    return {"accepted": True}


@app.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, body: CancelIn | None = None,
               request: Request = None):
    """Cooperatively cancel a running audit.

    Distinct from approval rejection: cancellation stops remaining workflow
    stages, preserves completed findings and the execution history, records
    who asked, releases the project's active-job reservation, and leaves the
    run in a terminal 'cancelled' state. Audits paused at human review are
    NOT cancellable here — they are resolved through the approval endpoint.
    """
    ident = _require(request, "audits.run")
    with _JOBS_LOCK:
        job = _JOBS.get(run_id)
        api_id = run_id if job is not None else None
        if job is None:
            # The caller may hold the internal ADK run id rather than the
            # API job id — resolve it to the owning live job.
            for aid, candidate in _JOBS.items():
                if candidate.get("internal") == run_id:
                    api_id, job = aid, candidate
                    break
    if job is None:
        raise HTTPException(
            404, "no live audit run; only a running audit can be cancelled")
    if job["done"].is_set():
        raise HTTPException(409, "audit already finished; nothing to cancel")
    if job["approval_wait"].is_set() and job["reply"] is None \
            or job.get("pause"):
        raise HTTPException(
            409, "audit is awaiting human approval; approve or reject it "
                 "through the approval endpoint instead of cancelling")
    if job.get("cancel_requested"):
        # Idempotent: a repeated cancel request is accepted, not an error.
        return {"run_id": api_id, "status": "cancelling",
                "already_requested": True}
    job["cancel_requested"] = True
    job["cancel_event"].set()
    actor = (ident.get("full_name") or ident.get("user_id")
             or "unknown")
    job["cancelled_by"] = actor
    reason = ((body.reason if body else "") or "")[:200]
    internal = job.get("internal")
    _persist(api_id, "cancelling", run_id=internal,
             cancelled_by=actor, cancel_reason=reason or None)
    if internal:
        store.put(internal, "meta", "cancel", {
            "requested_by": actor,
            "actor_id": ident.get("user_id"),
            "actor_role": ident.get("role"),
            "reason": reason,
            "requested_at": _utcnow_iso()})
        observability.emit(
            internal, "cancellation_requested", actor_type="human",
            actor=actor, status="requested",
            details={"reason_code": "user_requested"})
    return {"run_id": api_id, "status": "cancelling"}


@app.post("/runs/{run_id}/reaudit")
def reaudit(run_id: str, offline: bool = False,
            acknowledged_manifest_sha256: str | None = None,
            request: Request = None):
    _require(request, "audits.run")
    job = _JOBS.get(run_id)
    if job:
        project = job["project"]
    else:
        persisted = store.jobs().get(run_id)
        if persisted and persisted.get("project"):
            project = persisted["project"]
        else:
            project = (store.get(_resolve(run_id), "meta", "project")
                       or {}).get("folder")
    if not project:
        raise HTTPException(404, "project not found")
    return {"run_id": _start_audit(
        project, offline,
        acknowledged_manifest_sha256=acknowledged_manifest_sha256,
        actor=_identity(request))}


@app.get("/runs/{run_id}/compare")
def run_compare(run_id: str, request: Request = None):
    """Re-audit comparison: this run vs the previous decided run.

    Returns report.compare() output — resolved / still-open / new /
     requires-review / unverified findings, verdict changes, changed
    evidence files, disputed claims and per-finding action outcomes.
    compare() may persist 'close_test' records (its designed audit trail);
    it is otherwise read-only and creates no jobs.
    """
    _require(request, "audits.read")
    run = _resolve(run_id)
    project = (store.get(run, "meta", "project") or {}).get("folder") or ""
    from . import report as report_mod
    diff = report_mod.compare(run, project)
    return {"run_id": run, "project": project,
            "has_comparison": bool(diff), "comparison": diff}


def _resolve_report_run_id(run_id: str) -> str:
    """Resolve an API-addressable run id to the internal run id for reports.

    Accepts live job ids, persisted job ids and raw internal run ids —
    exactly the resolution the Markdown report endpoint has always used.
    """
    job = _JOBS.get(run_id)
    internal = job.get("internal") if job else None
    if internal is None:
        persisted = store.jobs().get(run_id)
        if persisted and persisted.get("run_id"):
            internal = persisted["run_id"]
    return internal or _resolve(run_id)


@app.get("/runs/{run_id}/report", response_class=PlainTextResponse)
def run_report(run_id: str, request: Request = None):
    _require(request, "reports.read")
    run = _resolve_report_run_id(run_id)
    from . import report as report_mod
    path = report_mod.build(run)
    return Path(path).read_text(encoding="utf-8")


@app.get("/runs/{run_id}/report.pdf")
def run_report_pdf(run_id: str, request: Request = None,
                   include_precise_observation_locations: bool = False):
    """Download the professional PDF audit report for a run.

    Generated from the run's stored snapshot only — it never starts an
    audit, never calls the model and mutates no findings or evidence.
    """
    _require(request, "reports.export")
    if include_precise_observation_locations and \
            not _precise_allowed(request):
        raise HTTPException(
            403, "including precise observation locations requires the "
                 "evidence.precise_locations permission (verified "
                 "credentials for ecologist reviewers)")
    run = _resolve_report_run_id(run_id)
    _audit_sensitive_access(
        run, "report_pdf_export", request,
        precise_observations=bool(include_precise_observation_locations))
    from . import pdf_report
    path = pdf_report.build_pdf(
        run, include_precise_observation_locations=include_precise_observation_locations)
    return FileResponse(path, media_type="application/pdf",
                        filename=f"fieldproof-{run_id}.pdf")


@app.get("/runs/{run_id}/evidence.zip")
def run_evidence_zip(run_id: str, request: Request = None):
    """Download the immutable evidence snapshot captured at ingestion.

    The archive contains the original project files exactly as they were
    when the audit ran — later edits to the live project folder are never
    included. Every file is re-hashed against the run's evidence manifest
    before packaging; a corrupted or missing snapshot fails closed.
    """
    _require(request, "evidence.export")
    # The ZIP ships the original evidence files verbatim — including any
    # coordinate-bearing sources — so it additionally requires the
    # precise-locations permission.
    authn.require_permission(_identity(request), "evidence.precise_locations")
    run = _resolve(run_id)
    _audit_sensitive_access(run, "evidence_zip_export", request)
    root, expected = _snapshot_root(run)

    seen = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if rel == "FIELDPROOF_EVIDENCE_MANIFEST.json":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        want = (expected.get(rel) or {}).get("sha256")
        if want is None or digest != want:
            raise HTTPException(
                409, f"evidence snapshot failed integrity verification "
                     f"for {rel!r}")
        seen[rel] = {"path": rel, "sha256": digest,
                     "bytes": path.stat().st_size}
    missing = sorted(set(expected) - set(seen))
    if missing:
        raise HTTPException(
            409, "evidence snapshot is incomplete; missing: "
                 + ", ".join(missing[:10]))

    snap = store.get(run, "meta", "evidence_snapshot") or {}
    man = store.get(run, "meta", "evidence_manifest") or {}
    manifest_body = {
        "run_id": run,
        "manifest_sha256": snap.get("manifest_sha256")
                           or man.get("manifest_sha256") or "",
        "files": [seen[rel] for rel in sorted(seen)],
    }
    fd, tmp_name = tempfile.mkstemp(prefix="fieldproof-evidence-",
                                    suffix=".zip")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_name, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in sorted(seen):
                zf.write(root / rel, rel)
            zf.writestr("FIELDPROOF_EVIDENCE_MANIFEST.json",
                        json.dumps(manifest_body, indent=2))
    except BaseException:
        os.unlink(tmp_name)
        raise
    return FileResponse(
        tmp_name, media_type="application/zip",
        filename=f"fieldproof-evidence-{run_id}.zip",
        background=BackgroundTask(os.unlink, tmp_name))


# ------------------------------------------------- review workbench (human) ----
# Human finding review, evidence requests and dispositions. These records are
# append-only and never modify the original finding; they are also separate
# from the AI adversarial 'review' records. Reviewer roles are self-declared.

def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _project_folder(run: str) -> str:
    return (store.get(run, "meta", "project") or {}).get("folder") or ""


def _approval_decision(run: str):
    return (store.get(run, "meta", "approval") or {}).get("decision")


def _manifest_sha(run: str) -> str:
    man = store.get(run, "meta", "evidence_manifest") or {}
    proj = store.get(run, "meta", "project") or {}
    return (man.get("manifest_sha256")
            or proj.get("evidence_manifest_sha256") or "")


def _review_locked(run: str) -> bool:
    """Finding-review decisions lock once the audit has a final decision."""
    return _approval_decision(run) in ("approve", "reject")


def _comparison(run: str, project: str) -> dict:
    from . import report as report_mod
    return report_mod.compare(run, project) if project else {}


def _finding_diff(run: str, project: str, finding_id: str):
    """(diff entry, full comparison) for a finding id, or (None, comparison)."""
    cmp_ = _comparison(run, project)
    for d in cmp_.get("finding_diffs", []):
        if d["finding_id"] == finding_id:
            return d, cmp_
    return None, cmp_


def _is_deterministic_finding(node: str) -> bool:
    from . import checks
    return node in checks.CHECKS


def _resolve_eligibility(run: str, project: str, finding_id: str):
    """Classify a finding for review decisions.

    Returns (current_finding, diff, previous_run). `diff` is the structured
    comparison entry when the finding comes from the approved baseline.
    """
    current = store.get(run, "finding", finding_id)
    prev = store.previous_run(project, run) if project else None
    diff, _ = _finding_diff(run, project, finding_id)
    return current, diff, prev


def _evidence_ok(run: str, prev: str | None, evidence_ids: list[str],
                 current_only: bool = False) -> list[str]:
    """Evidence IDs that resolve in neither the current nor baseline run."""
    bad = []
    for eid in evidence_ids:
        if store.lookup(run, eid) is not None:
            continue
        if not current_only and prev and store.lookup(prev, eid) is not None:
            continue
        bad.append(eid)
    return bad


@app.get("/runs/{run_id}/review-workbench")
def review_workbench(run_id: str, request: Request = None):
    """Everything the human review workbench needs for one audit run."""
    _require(request, "findings.review")
    run = _resolve(run_id)
    project = _project_folder(run)
    findings = {fid: _enrich_finding(f)
                for fid, f in store.all_(run, "finding").items()}
    actions = store.all_(run, "action")
    action_tracking = store.all_(run, "action_status_latest")
    claims = store.all_(run, "claim")
    verdicts = store.all_(run, "verdict")
    latest = store.all_(run, "human_review_latest")
    events = sorted(store.all_(run, "human_review_event").values(),
                    key=lambda e: (e.get("timestamp") or "", e.get("event_id") or ""))
    requests = store.all_(run, "evidence_request")
    req_events = store.all_(run, "evidence_request_event")
    by_request: dict[str, list] = {}
    for ev in sorted(req_events.values(),
                     key=lambda e: (e.get("timestamp") or "",
                                    e.get("event_id") or "")):
        by_request.setdefault(ev.get("request_id"), []).append(ev)
    request_list = []
    for r in sorted(requests.values(),
                    key=lambda r: (r.get("created_at") or "", r.get("id") or "")):
        request_list.append({**r, "events": by_request.get(r.get("id"), [])})
    comparison = _comparison(run, project)
    pending = [d for d in comparison.get("finding_diffs", [])
               if d.get("outcome") in ("requires_review", "unverified")]
    awaiting = [f["id"] for f in findings.values() if f["id"] not in latest]
    decisions = {}
    for e in latest.values():
        d = e.get("decision")
        decisions[d] = decisions.get(d, 0) + 1
    return {
        "run_id": run,
        "project": project,
        "locked": _review_locked(run),
        "approval": store.get(run, "meta", "approval") or {"decision": "pending"},
        "findings": list(findings.values()),
        "actions": [
            {
                **action,
                "tracking_status": (
                    action_tracking.get(fid) or {}
                ).get("status", "proposed"),
                "tracking_reviewer": (
                    action_tracking.get(fid) or {}
                ).get("reviewer"),
                "tracking_note": (
                    action_tracking.get(fid) or {}
                ).get("note"),
                "tracking_timestamp": (
                    action_tracking.get(fid) or {}
                ).get("timestamp"),
                "tracking_evidence_ids": (
                    action_tracking.get(fid) or {}
                ).get("evidence_ids") or [],
            }
            for fid, action in actions.items()
        ],
        "claims": [{"claim": c, "verdict": verdicts.get(cid, {})}
                   for cid, c in claims.items()],
        "latest_reviews": latest,
        "review_events": events,
        "evidence_requests": request_list,
        "dispositions": store.all_(run, "disposition"),
        "has_comparison": bool(comparison),
        "comparison": comparison,
        "baseline": comparison.get("baseline"),
        "pending_comparison": pending,
        "claims_requiring_review": sorted(
            cid for cid, v in verdicts.items()
            if v.get("human_review_required") or v.get("disputed")),
        "summary": {
            "awaiting_review": len(awaiting) + len(pending),
            "confirmed": decisions.get("confirm", 0),
            "disputed": decisions.get("dispute", 0),
            "not_applicable": decisions.get("not_applicable", 0),
            "resolved": decisions.get("resolve", 0),
            "evidence_requests_open": sum(
                1 for r in request_list if r.get("status") == "open"),
            "comparison_requires_review": len(
                comparison.get("requires_review", [])),
        },
        "evidence_manifest_sha256": _manifest_sha(run),
    }


@app.post("/runs/{run_id}/finding-reviews")
def submit_finding_review(run_id: str, body: FindingReviewIn,
                          request: Request):
    """Record a human reviewer's decision on a finding.

    confirm / dispute / not_applicable annotate a finding without changing
    it. resolve applies only to an AI-only finding that existed in the
    approved baseline, disappeared in this run, and is classified
    requires_review by report.compare() — it writes a validated disposition
    that the comparison engine honours. Deterministic findings can never be
    manually resolved.
    """
    authn.require_permission(_identity(request), "findings.review")
    actor = _actor_fields(request, body.reviewer, body.declared_role)
    run = _resolve(run_id)
    if _review_locked(run):
        raise HTTPException(409, "this audit already has a final "
                                 "approve/reject decision; start a re-audit "
                                 "to change finding reviews")
    if not body.acknowledge:
        raise HTTPException(400, "evidence-review acknowledgement is required")
    project = _project_folder(run)
    decision = body.decision
    rationale = body.rationale
    if decision in ("dispute", "not_applicable", "resolve") \
            and len(rationale) < 10:
        raise HTTPException(
            400, f"decision '{decision}' requires a substantive written "
                 "rationale (at least 10 characters)")

    current, diff, prev = _resolve_eligibility(run, project, body.finding_id)
    if current is None and diff is None:
        raise HTTPException(404, "finding not found in this run or its "
                                 "approved-baseline comparison")

    disappeared_baseline = current is None and diff is not None \
        and diff.get("current_finding") is None
    if decision == "resolve":
        if current is not None:
            raise HTTPException(
                400, "resolve applies only to findings that disappeared "
                     "from the approved baseline; a finding still present "
                     "in this run cannot be manually resolved")
        if not disappeared_baseline or diff.get("outcome") != "requires_review":
            raise HTTPException(
                400, "resolve requires a baseline AI finding whose "
                     "disappearance report.compare() classifies as "
                     "requires_review")
        node = (diff.get("previous_finding") or {}).get("node", "")
        if _is_deterministic_finding(node):
            raise HTTPException(
                400, "deterministic findings cannot be manually resolved; "
                     "they require a passing deterministic closing test")
        if diff.get("outcome") == "unverified":
            raise HTTPException(400, "unverified findings cannot be resolved")
        if not body.evidence_ids:
            raise HTTPException(
                400, "resolve requires at least one evidence ID from the "
                     "current audit snapshot")
        bad = _evidence_ok(run, prev, body.evidence_ids, current_only=True)
        if bad:
            raise HTTPException(
                400, f"evidence IDs do not resolve in the current audit "
                     f"snapshot: {', '.join(bad)}")

    # not_applicable on a disappeared baseline finding also records a human
    # disposition so report.compare() reports the distinct outcome.
    write_disposition = False
    disposition_decision = None
    if disappeared_baseline and decision in ("resolve", "not_applicable"):
        node = (diff.get("previous_finding") or {}).get("node", "")
        eligible = diff.get("outcome") == "requires_review" \
            and not _is_deterministic_finding(node)
        if decision == "resolve":
            write_disposition = eligible
        elif eligible:
            write_disposition = True
            disposition_decision = "not_applicable"
    if decision == "resolve":
        disposition_decision = "resolved"

    if body.evidence_ids:
        bad = _evidence_ok(run, prev, body.evidence_ids)
        if bad:
            raise HTTPException(
                400, f"evidence IDs do not resolve in this audit snapshot: "
                     f"{', '.join(bad)}")

    # Record which run each cited evidence ID actually resolves in, so
    # traceability can represent cross-run citations explicitly.
    evidence_sources = {}
    for eid in body.evidence_ids:
        if store.lookup(run, eid) is not None:
            evidence_sources[eid] = run
        elif prev and store.lookup(prev, eid) is not None:
            evidence_sources[eid] = prev

    related_finding = current or ((diff or {}).get("previous_finding") or {})
    claim_ids = list(related_finding.get("claim_ids") or [])
    if related_finding.get("claim_id"):
        claim_ids.append(related_finding["claim_id"])
    claim_ids = sorted(set(claim_ids))
    claim_id = claim_ids[0] if len(claim_ids) == 1 else None
    now = _utcnow()
    event = {
        "event_id": uuid.uuid4().hex,
        "finding_id": body.finding_id,
        "claim_id": claim_id,
        "claim_ids": claim_ids,
        "run_id": run,
        "reviewer": actor["reviewer"],
        "declared_role": actor["declared_role"],
        "actor_id": actor["actor_id"],
        "actor_role": actor["actor_role"],
        "credentials_status": actor["credentials_status"],
        "decision": decision,
        "rationale": rationale,
        "evidence_ids": list(body.evidence_ids),
        "evidence_sources": evidence_sources,
        "timestamp": now,
        "evidence_manifest_sha256": _manifest_sha(run),
    }
    store.put(run, "human_review_event", event["event_id"], event)
    store.put(run, "human_review_latest", body.finding_id, event)
    if write_disposition:
        store.put(run, "disposition", body.finding_id, {
            "decision": disposition_decision,
            "reviewer": actor["reviewer"],
            "declared_role": actor["declared_role"],
            "actor_id": actor["actor_id"],
            "note": rationale,
            "evidence_ids": list(body.evidence_ids),
            "timestamp": now,
            "run_id": run,
        })
    observability.emit(
        run, "human_finding_decision", actor_type="human",
        actor=actor["reviewer"], status=decision,
        details={"finding_id": body.finding_id, "decision": decision,
                 "actor_id": actor["actor_id"], "actor_role": actor["actor_role"],
                 "evidence_ids": list(body.evidence_ids)})
    return {"event": event}


@app.post("/runs/{run_id}/evidence-requests")
def create_evidence_request(run_id: str, body: EvidenceRequestIn,
                            request: Request):
    """Open an evidence request against a finding (status: open)."""
    authn.require_permission(_identity(request), "evidence.request")
    actor = _actor_fields(request, body.reviewer)
    run = _resolve(run_id)
    if _review_locked(run):
        raise HTTPException(
            409,
            "This audit is finalised. Start a re-audit "
            "to create new evidence requests.")
    project = _project_folder(run)
    related_finding = store.get(run, "finding", body.finding_id)
    if related_finding is None:
        prev = store.previous_run(project, run) if project else None
        related_finding = store.get(prev, "finding", body.finding_id) if prev else None
        if related_finding is None:
            raise HTTPException(404, "finding not found in this run or its "
                                     "approved-baseline comparison")
    claim_ids = list(related_finding.get("claim_ids") or [])
    if related_finding.get("claim_id"):
        claim_ids.append(related_finding["claim_id"])
    claim_ids = sorted(set(claim_ids))
    claim_id = claim_ids[0] if len(claim_ids) == 1 else None
    req_id = uuid.uuid4().hex
    now = _utcnow()
    rec = {
        "id": req_id,
        "run_id": run,
        "finding_id": body.finding_id,
        "claim_id": claim_id,
        "claim_ids": claim_ids,
        "request_type": body.request_type,
        "description": body.description,
        "requested_item": body.description,
        "instructions": body.description,
        "requested_from": body.requested_from,
        "due_date": body.due_date,
        "reviewer": actor["reviewer"],
        "actor_id": actor["actor_id"],
        "created_at": now,
        "status": "open",
    }
    store.put(run, "evidence_request", req_id, rec)
    event = {
        "event_id": uuid.uuid4().hex,
        "request_id": req_id,
        "finding_id": body.finding_id,
        "claim_id": claim_id,
        "claim_ids": claim_ids,
        "event": "created",
        "run_id": run,
        "reviewer": actor["reviewer"],
        "actor_id": actor["actor_id"],
        "timestamp": now,
        "evidence_manifest_sha256": _manifest_sha(run),
    }
    store.put(run, "evidence_request_event", event["event_id"], event)
    observability.emit(
        run, "human_evidence_requested", actor_type="human",
        actor=actor["reviewer"], status="open",
        details={"request_id": req_id, "finding_id": body.finding_id,
                 "request_type": body.request_type,
                 "actor_id": actor["actor_id"]})
    return {"request": {**rec, "events": [event]}}


@app.post("/runs/{run_id}/evidence-requests/{request_id}/fulfill")
def fulfill_evidence_request(run_id: str, request_id: str,
                             body: EvidenceRequestFulfilIn,
                             request: Request):
    """Fulfil an open evidence request with evidence from a later run.

    The submission run must belong to the same project and actually contain
    every supplied evidence ID. Fulfilment never resolves the finding itself.
    """
    authn.require_permission(_identity(request), "evidence.request")
    actor = _actor_fields(request, body.reviewer)
    run = _resolve(run_id)
    req = store.get(run, "evidence_request", request_id)
    if req is None:
        raise HTTPException(404, "evidence request not found")
    if req.get("status") != "open":
        raise HTTPException(409, "evidence request already fulfilled")
    project = _project_folder(run)
    sub = _resolve(body.submission_run_id)
    sub_project = _project_folder(sub)
    if project and sub_project != project:
        raise HTTPException(
            400, "submission run belongs to a different project")
    bad = [e for e in body.evidence_ids if store.lookup(sub, e) is None]
    if bad:
        raise HTTPException(
            400, f"evidence IDs not present in submission run "
                 f"{body.submission_run_id}: {', '.join(bad)}")
    now = _utcnow()
    req.update({
        "status": "fulfilled",
        "submission_run_id": sub,
        "submission_api_run_id": body.submission_run_id,
        "evidence_ids": list(body.evidence_ids),
        "fulfilled_by": actor["reviewer"],
        "fulfilled_by_actor_id": actor["actor_id"],
        "fulfil_note": body.note,
        "fulfilled_at": now,
    })
    store.put(run, "evidence_request", request_id, req)
    event = {
        "event_id": uuid.uuid4().hex,
        "request_id": request_id,
        "finding_id": req.get("finding_id"),
        "claim_id": req.get("claim_id"),
        "claim_ids": req.get("claim_ids", []),
        "event": "fulfilled",
        "run_id": run,
        "reviewer": actor["reviewer"],
        "actor_id": actor["actor_id"],
        "note": body.note,
        "submission_run_id": sub,
        "evidence_ids": list(body.evidence_ids),
        "timestamp": now,
    }
    store.put(run, "evidence_request_event", event["event_id"], event)
    observability.emit(
        run, "human_evidence_request_fulfilled", actor_type="human",
        actor=actor["reviewer"], status="fulfilled",
        details={"request_id": request_id,
                 "finding_id": req.get("finding_id"),
                 "submission_run_id": sub,
                 "evidence_ids": list(body.evidence_ids),
                 "actor_id": actor["actor_id"]})
    return {"request": req}


# ------------------------------------------------- biodiversity reference --
# External reference data (NBN Atlas, GBIF, Natural England, ...). These
# endpoints expose lookup context only — records are never project survey
# evidence and never feed deterministic NBW checks.

def _bio_unavailable() -> HTTPException:
    return HTTPException(503, "biodiversity reference database unavailable")


def _biodiversity_access_event(action: str, request: Request,
                               **extra) -> None:
    """Record a sensitive biodiversity-data access event. Precise
    reference locations are third-party ecological data — access is
    audited like evidence precise-location access."""
    ident = _identity(request)
    store.put("biodiversity", "access_event", uuid.uuid4().hex, {
        "event": action, "at": _utcnow_iso(),
        "actor_id": ident.get("user_id"),
        "actor_role": ident.get("role"),
        "is_user": bool(ident.get("is_user")), **extra})


@app.get("/biodiversity/status")
def biodiversity_status(request: Request = None):
    _require(request, "biodiversity.read")
    return biodiversity.status()


@app.get("/biodiversity/datasets")
def biodiversity_datasets(request: Request = None):
    _require(request, "biodiversity.read")
    try:
        return {"datasets": biodiversity.datasets()}
    except FileNotFoundError:
        raise _bio_unavailable()


@app.get("/biodiversity/records")
def biodiversity_records(request: Request = None,
                        scientific_name: str = "",
                        taxon_group: str = "",
                        source_id: str = "",
                        source_provider: str = "",
                        record_kind: str = "",
                        verification_status: str = "",
                        spatial_resolution_m: float | None = None,
                        lat: float | None = None,
                        lon: float | None = None,
                        radius_km: float = 5.0,
                        date_from: str = "",
                        date_to: str = "",
                        occurrence_status: str = "",
                        include_preview: bool = True,
                        limit: int = 50,
                        offset: int = 0):
    _require(request, "biodiversity.query")
    if (lat is None) != (lon is None):
        raise HTTPException(422, "lat and lon must be provided together")
    if lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(422, "coordinates out of range")
    q = biodiversity_schemas.RecordQuery(
        scientific_name=scientific_name, taxon_group=taxon_group,
        source_id=source_id, source_provider=source_provider,
        record_kind=record_kind, verification_status=verification_status,
        spatial_resolution_m=spatial_resolution_m,
        lat=lat, lon=lon, radius_km=radius_km,
        date_from=date_from, date_to=date_to,
        occurrence_status=occurrence_status,
        include_preview=include_preview,
        limit=min(max(limit, 1), 500), offset=max(offset, 0))
    try:
        result = biodiversity.query(q.model_dump())
    except FileNotFoundError:
        raise _bio_unavailable()
    precise = _precise_allowed(request)
    if precise:
        _biodiversity_access_event("biodiversity_precise_access", request,
                                   record_count=len(result.get("records")
                                                   or []))
    else:
        result["records"] = [
            biodiversity_privacy.sanitize_record(r, allow_precise=False)
            for r in result.get("records") or []]
        filters = result.get("filters")
        if isinstance(filters, dict):
            for key in ("lat", "lon", "latitude", "longitude"):
                filters.pop(key, None)
    return result


@app.get("/biodiversity/records/{record_id}")
def biodiversity_record(record_id: str, request: Request = None):
    _require(request, "biodiversity.read")
    try:
        rec = biodiversity.get(record_id)
        if rec is None:
            raise HTTPException(404, "reference record not found")
        precise = _precise_allowed(request)
        if precise:
            _biodiversity_access_event("biodiversity_precise_access", request,
                                       record_id=record_id)
            rec["raw_properties"] = biodiversity.raw_properties(record_id) or {}
            return rec
        return biodiversity_privacy.sanitize_record(rec, allow_precise=False)
    except FileNotFoundError:
        raise _bio_unavailable()


@app.post("/biodiversity/nbn/search")
def biodiversity_nbn_search(body: biodiversity_schemas.NbnSearchIn,
                            request: Request = None):
    """Live NBN Atlas lookup — external context only, never persisted."""
    _require(request, "biodiversity.query")
    precise = _precise_allowed(request)
    try:
        result = biodiversity.nbn_search(body.model_dump())
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"NBN Atlas lookup failed: {exc}")
    if precise:
        _biodiversity_access_event("biodiversity_precise_access", request,
                                   record_count=len(result.get("records")
                                                   or []),
                                   source_id="nbn_atlas_live")
    else:
        result["records"] = [
            biodiversity_privacy.sanitize_record(r, allow_precise=False)
            for r in result.get("records") or []]
    return result


@app.post("/biodiversity/links", status_code=201)
def biodiversity_link_create(body: biodiversity_schemas.LinkIn,
                             request: Request = None):
    _require(request, "biodiversity.link")
    actor = _identity(request)
    if body.project:
        _project_dir_or_404(body.project)
        tenancy_access.require_project_access(actor, body.project)
    if body.run_id:
        internal = _resolve(body.run_id)  # 404 on unknown run
        run_project = _project_folder(internal)
        if run_project:
            tenancy_access.require_project_access(actor, run_project)
    try:
        return biodiversity.create_link(
            body.model_dump(),
            created_by=actor.get("user_id") or actor.get("full_name") or "")
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except FileNotFoundError:
        raise _bio_unavailable()


@app.get("/biodiversity/links")
def biodiversity_link_list(project: str = "", run_id: str = "",
                          record_id: str = "", request: Request = None):
    _require(request, "biodiversity.read")
    precise = _precise_allowed(request)
    try:
        links = biodiversity.links(project=project, run_id=run_id,
                                   record_id=record_id)
    except FileNotFoundError:
        raise _bio_unavailable()
    links = tenancy_access.filter_links(_identity(request), links)
    if not precise:
        # query_context can retain geographic filter parameters — strip
        # precise-location keys before displaying stored context.
        for link in links:
            ctx = link.get("query_context")
            if isinstance(ctx, dict):
                link["query_context"] = \
                    biodiversity_privacy.sanitize_value(ctx)
    return {"links": links}


@app.post("/biodiversity/permission-decisions", status_code=201)
def biodiversity_permission_decision_create(
        body: biodiversity_schemas.PermissionDecisionIn,
        request: Request = None):
    """Record or revoke a provider permission decision (grant/deny).

    Decisions are append-only: a later ``deny`` revokes an earlier grant for
    the same source/record/scope. Only authenticated administrators may make
    these legal-reuse decisions; the service key cannot.
    """
    actor = _require(request, "biodiversity.permissions.manage")
    decision = body.model_dump()
    decision["decided_by"] = actor.get("user_id") or actor.get("full_name") \
        or "administrator"
    decision["decided_by_role"] = actor.get("role")
    try:
        return biodiversity.record_permission_decision(decision)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except biodiversity_licensing.PermissionDecisionStoreError:
        raise HTTPException(
            status_code=503,
            detail=(
                "Permission history is unavailable. "
                "No permission decision was recorded."
            ),
        )


@app.get("/biodiversity/permission-decisions")
def biodiversity_permission_decision_list(
        source_id: str = "", record_id: str = "", scope: str = "",
        request: Request = None):
    _require(request, "biodiversity.permissions.manage")
    try:
        return {"decisions": biodiversity.permission_decisions(
            source_id=source_id, record_id=record_id, scope=scope)}
    except biodiversity_licensing.PermissionDecisionStoreError:
        raise HTTPException(
            status_code=503,
            detail=(
                "Permission history is unavailable. "
                "No permission decisions can be listed."
            ),
        )


@app.get("/biodiversity/export.csv")
def biodiversity_export(request: Request = None,
                       scientific_name: str = "", taxon_group: str = "",
                       source_id: str = "", lat: float | None = None,
                       lon: float | None = None, radius_km: float = 5.0,
                       date_from: str = "", date_to: str = "",
                       record_kind: str = "", verification_status: str = "",
                       commercial_use: bool = False,
                       limit: int = 500):
    """CSV export of reference records — always includes licence columns.

    The reuse context is server-side: ``FIELDPROOF_ASSUME_COMMERCIAL_USE``
    defaults to commercial, and the ``commercial_use`` query parameter can
    only tighten checks — a caller can never disable licence gating.
    """
    _require(request, "biodiversity.export")
    if (lat is None) != (lon is None):
        raise HTTPException(422, "lat and lon must be provided together")
    q = biodiversity_schemas.RecordQuery(
        scientific_name=scientific_name, taxon_group=taxon_group,
        source_id=source_id, record_kind=record_kind,
        verification_status=verification_status,
        lat=lat, lon=lon, radius_km=radius_km,
        date_from=date_from, date_to=date_to, limit=limit)
    # Server-side reuse context wins; the client flag may only add checks.
    commercial = bool(config.ASSUME_COMMERCIAL_USE) or bool(commercial_use)
    try:
        cols, rows = biodiversity.export(q.model_dump(),
                                         commercial_use=commercial)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    except biodiversity_licensing.PermissionDecisionStoreError:
        raise HTTPException(
            status_code=503,
            detail=(
                "Permission history is unavailable. "
                "No records can be exported."
            ),
        )
    except FileNotFoundError:
        raise _bio_unavailable()
    precise = _precise_allowed(request)
    if precise:
        _biodiversity_access_event("biodiversity_precise_access", request,
                                   record_count=len(rows))
    else:
        # Strip precise-location columns for callers without permission.
        drop = {i for i, c in enumerate(cols)
                if c.lower() in biodiversity_privacy.PRECISE_FIELDS}
        if drop:
            cols = [c for i, c in enumerate(cols) if i not in drop]
            rows = [[v for i, v in enumerate(r) if i not in drop]
                    for r in rows]
    ident = _identity(request)
    store.put("biodiversity", "access_event", uuid.uuid4().hex, {
        "event": "reference_export", "at": _utcnow_iso(),
        "actor_id": ident.get("user_id"), "actor_role": ident.get("role"),
        "rows": len(rows), "commercial_use": commercial,
        "filters": q.model_dump()})
    import csv as _csv, io as _io
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    return PlainTextResponse(
        buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition":
                 "attachment; filename=biodiversity_reference_export.csv"})


@app.post("/biodiversity/import")
def biodiversity_import(request: Request = None, normalize: bool = True):
    """Re-run normalize + SQLite import from the data dir's raw/ downloads.

    Synchronous; intended for operator use after download_sources.py /
    download_nbn_occurrences.py have populated raw/. `normalize=false` reuses
    the existing normalized CSV and only rebuilds the SQLite reference DB.
    Requires projects.manage (operational permission — imports rewrite the
    reference DB).
    """
    _require(request, "projects.manage")
    from .biodiversity import import_service
    try:
        return import_service.run_import(normalize=normalize)
    except Exception as exc:
        raise HTTPException(500, f"reference import failed: {exc}")


@app.get("/runs/{run_id}/external-context")
def run_external_context(run_id: str, request: Request = None):
    """The external biodiversity reference snapshot captured at ingest."""
    _require(request, "biodiversity.read")
    run = _resolve(run_id)
    snap = biodiversity.run_context(run)
    if snap is None:
        raise HTTPException(404, "no external reference context for this run")
    return snap
