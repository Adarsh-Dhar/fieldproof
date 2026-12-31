import os
import subprocess
from pathlib import Path

MODEL = os.getenv("FIELDPROOF_MODEL", "gemini-3.1-flash-lite")
PROJECTS = Path(os.getenv("FIELDPROOF_PROJECTS", "demo/projects")).resolve()
OUTPUT = Path(os.getenv("FIELDPROOF_OUTPUT", "runs")).resolve()
RULEBOOK = Path(os.getenv("FIELDPROOF_RULEBOOK", Path(__file__).with_name("rules.yaml"))).resolve()
USE_GBIF = os.getenv("FIELDPROOF_GBIF", "0") == "1"
MAX_REVIEW_ROUNDS = 2
AGENT_RETRIES = int(os.getenv("FIELDPROOF_AGENT_RETRIES", "6"))
# Per-audit provider circuit breaker: open after this many consecutive
# transient provider failures, or immediately for terminal quota/auth/billing.
AGENT_CIRCUIT_FAILURE_THRESHOLD = int(
    os.getenv("FIELDPROOF_AGENT_CIRCUIT_FAILURE_THRESHOLD", "3"))
# Hard cap per agent call. A hung upstream request (e.g. a stalled streaming
# response after a 503) must become a retryable failure, not an infinite wait.
AGENT_TIMEOUT = float(os.getenv("FIELDPROOF_AGENT_TIMEOUT", "300"))
# Minimum seconds between LLM agent calls. Free-tier Gemini keys allow only
# ~10-15 requests/minute; without pacing, parallel check nodes burst past it
# and agents fail even with retries. 6s (~10 calls/min) is a safe starting
# point for low-quota accounts; 0 disables pacing.
AGENT_MIN_INTERVAL = float(os.getenv("FIELDPROOF_AGENT_MIN_INTERVAL", "6"))
MAX_FILE_BYTES = int(os.getenv("FIELDPROOF_MAX_FILE_MB", "50")) * 1024 * 1024
# API server settings (fieldproof.api)
# FIELDPROOF_ENV: "development" (default) allows auth-free local use;
# "production" requires authentication secrets and explicit CORS origins.
ENV = os.getenv("FIELDPROOF_ENV", "development").strip().lower()
API_KEY = os.getenv("FIELDPROOF_API_KEY", "")
# Separate secret used to sign session tokens — never reuse API_KEY.
TOKEN_SECRET = os.getenv("FIELDPROOF_TOKEN_SECRET", "")
TOKEN_TTL_SECONDS = int(os.getenv("FIELDPROOF_TOKEN_TTL_HOURS", "12")) * 3600
RATE_LIMIT_PER_MIN = int(os.getenv("FIELDPROOF_RATE_LIMIT", "300"))
UPLOAD_RATE_LIMIT_PER_MIN = int(os.getenv("FIELDPROOF_UPLOAD_RATE_LIMIT", "120"))
# Authentication endpoints get a stricter per-IP budget than ordinary API
# traffic. This is a local/single-worker abuse-control layer, not a substitute
# for an upstream WAF or account-based risk engine.
LOGIN_RATE_LIMIT_PER_MIN = int(os.getenv("FIELDPROOF_LOGIN_RATE_LIMIT", "10"))
# Self-service registration is opt-in. Local test accounts should be created
# by an administrator/CLI; public signup must not be silently available.
ALLOW_SELF_REGISTRATION = os.getenv(
    "FIELDPROOF_ALLOW_SELF_REGISTRATION", "0").strip().lower() in ("1", "true", "yes")
# Intended reuse context for biodiversity reference exports. A
# commercially operated deployment must assume commercial use; callers
# can never downgrade this via a query parameter.
ASSUME_COMMERCIAL_USE = os.getenv(
    "FIELDPROOF_ASSUME_COMMERCIAL_USE", "1").strip().lower() in ("1", "true", "yes")
# Separation of duties: when "1", a user may approve an audit they
# themselves started — every such approval is flagged as a recorded
# exception in the approval record. Default "0" blocks self-approval.
ALLOW_SELF_APPROVAL = os.getenv("FIELDPROOF_ALLOW_SELF_APPROVAL", "0") == "1"
# Optional Auth0 OIDC SSO. When both are set, bearer tokens issued by Auth0
# (RS256 JWTs verified against the tenant JWKS) are accepted as user
# identities; FieldProof still owns roles, permissions and credentials.
AUTH0_DOMAIN = os.getenv("FIELDPROOF_AUTH0_DOMAIN", "").strip()
AUTH0_AUDIENCE = os.getenv("FIELDPROOF_AUTH0_AUDIENCE", "").strip()
# Public SPA client id — not a secret, exposed via /auth/config.
AUTH0_CLIENT_ID = os.getenv("FIELDPROOF_AUTH0_CLIENT_ID", "").strip()
# Namespaced claim an Auth0 Action can set to pre-assign a FieldProof role.
AUTH0_ROLE_CLAIM = os.getenv(
    "FIELDPROOF_AUTH0_ROLE_CLAIM", "https://fieldproof/role").strip()
AUTH0_ENABLED = bool(AUTH0_DOMAIN and AUTH0_AUDIENCE
                     and AUTH0_CLIENT_ID)
# In deployments that rely on SSO, Auth0 must be fully configured — a
# partially configured tenant silently falls back to password auth.
REQUIRE_AUTH0 = os.getenv(
    "FIELDPROOF_REQUIRE_AUTH0", "0").strip().lower() in ("1", "true", "yes")
# When enabled, /readyz fails if customer projects are not assigned to
# restricted workspaces with active memberships (multi-organisation
# deployments). Single-consultancy deployments can leave this off.
ENFORCE_TENANCY = os.getenv(
    "FIELDPROOF_ENFORCE_TENANCY", "0").strip().lower() in ("1", "true", "yes")
TIMEZONE = "Europe/London"

# Persistent location for professional rulebook sign-off sidecars. Kept
# under OUTPUT (the persistent data dir in production) so signed
# verification records survive code deployments — unlike the rulebook
# files themselves, which live with the source tree.
RULEBOOK_SIGNOFF_DIR = Path(
    os.getenv(
        "FIELDPROOF_RULEBOOK_SIGNOFF_DIR",
        str(OUTPUT / "rulebook_signoffs"),
    )
).resolve()
# When enabled, final audit approval is refused unless the rulebook
# snapshot captured at run start carries a complete professional
# sign-off. Reject decisions are never gated.
REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL = os.getenv(
    "FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL",
    "0",
).strip().lower() in ("1", "true", "yes")
# When enabled, /readyz fails unless the external reference database
# exists, passes a quick integrity check and contains registered,
# non-empty datasets.
REQUIRE_REFERENCE_DATA = os.getenv(
    "FIELDPROOF_REQUIRE_REFERENCE_DATA",
    "0",
).strip().lower() in ("1", "true", "yes")

# Scheduled off-site backups (scripts/backup_scheduler.py). Interval is in
# seconds; 0 disables the scheduler entirely. A single backend instance is
# required — there is no distributed lock.
BACKUP_INTERVAL_SECONDS = int(
    os.getenv("FIELDPROOF_BACKUP_INTERVAL_SECONDS", "0"))
BACKUP_RETRY_SECONDS = int(
    os.getenv("FIELDPROOF_BACKUP_RETRY_SECONDS", "900"))
BACKUP_STATE_FILE = Path(
    os.getenv(
        "FIELDPROOF_BACKUP_STATE_FILE",
        str(OUTPUT.parent / "backup_state.json"),
    )
).resolve()

# Audit scope. FieldProof is an evidence audit, not a regulatory certification.
JURISDICTION = "England"
SURVEY_TYPE = "NBW"  # night-time bat walkover only; not static detectors, emergence or back-tracking
GUIDANCE = {
    "organization": "Bat Conservation Trust",
    "document": "Bat Surveys for Professional Ecologists",
    "edition": 4,
    "amendment_date": "2024-03-25",
}
ASSESSMENT_DATE = os.getenv("FIELDPROOF_ASSESSMENT_DATE", "")  # ISO date; defaults to project as_of / today
APP_VERSION = os.getenv("FIELDPROOF_VERSION", "2.2.0")

# External biodiversity reference data (Goal A: contextual lookups only).
# The source registry/schemas live in reference_data/; mutable raw archives,
# normalized output and reports go under REFERENCE_DATA_DIR (persistent /data
# in Docker). The reference DB is separate from the per-run audit store.
REFERENCE_DATA_DIR = Path(os.getenv(
    "FIELDPROOF_REFERENCE_DATA_DIR", "reference_data")).resolve()
REFERENCE_DB = Path(os.getenv(
    "FIELDPROOF_REFERENCE_DB",
    str(REFERENCE_DATA_DIR / "fieldproof_reference_data.sqlite"))).resolve()
# Reference DB provider: "local" keeps the SQLite file/packaged preview path;
# "turso" reads the imported reference database over libsql/Turso. The large
# production reference corpus lives remotely so Railway only stores app data.
REFERENCE_DB_MODE = os.getenv(
    "FIELDPROOF_REFERENCE_DB_MODE", "local").strip().lower()
TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "")
NBN_ENABLED = os.getenv("FIELDPROOF_NBN_ENABLED", "0") == "1"
NBN_TIMEOUT_SECONDS = float(os.getenv("FIELDPROOF_NBN_TIMEOUT_SECONDS", "30"))
NBN_MAX_RECORDS_PER_QUERY = int(os.getenv(
    "FIELDPROOF_NBN_MAX_RECORDS_PER_QUERY", "2000"))
REFERENCE_DEFAULT_RADIUS_KM = float(os.getenv(
    "FIELDPROOF_REFERENCE_DEFAULT_RADIUS_KM", "5"))
REFERENCE_MAX_RADIUS_KM = float(os.getenv(
    "FIELDPROOF_REFERENCE_MAX_RADIUS_KM", "10"))


def validate_reference_config() -> list:
    """Startup checks for the reference-data settings; empty list = OK."""
    problems = []
    if not (0 < REFERENCE_MAX_RADIUS_KM <= 10):
        problems.append("FIELDPROOF_REFERENCE_MAX_RADIUS_KM must be > 0 and "
                        "<= 10 (NBN location API radius limit)")
    if not (0 < REFERENCE_DEFAULT_RADIUS_KM <= REFERENCE_MAX_RADIUS_KM):
        problems.append("FIELDPROOF_REFERENCE_DEFAULT_RADIUS_KM must be > 0 "
                        "and <= FIELDPROOF_REFERENCE_MAX_RADIUS_KM")
    if not (0 < NBN_TIMEOUT_SECONDS <= 300):
        problems.append("FIELDPROOF_NBN_TIMEOUT_SECONDS must be in (0, 300]")
    if not (0 < NBN_MAX_RECORDS_PER_QUERY <= 20000):
        problems.append("FIELDPROOF_NBN_MAX_RECORDS_PER_QUERY must be in "
                        "(0, 20000]")
    if REFERENCE_DB_MODE not in ("local", "turso"):
        problems.append("FIELDPROOF_REFERENCE_DB_MODE must be 'local' or "
                        "'turso'")
    elif REFERENCE_DB_MODE == "turso":
        if not TURSO_DATABASE_URL:
            problems.append("TURSO_DATABASE_URL is required when "
                            "FIELDPROOF_REFERENCE_DB_MODE=turso")
        if not TURSO_AUTH_TOKEN:
            problems.append("TURSO_AUTH_TOKEN is required when "
                            "FIELDPROOF_REFERENCE_DB_MODE=turso")
    return problems


def require_reference_config() -> None:
    problems = validate_reference_config()
    if problems:
        raise RuntimeError("FieldProof reference-data configuration invalid: "
                           + "; ".join(problems))


def _git_revision() -> str:
    """Best-effort source revision for local runs; empty outside a checkout."""
    root = Path(__file__).resolve().parents[1]
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
            text=True, timeout=2, check=True).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root, capture_output=True,
            text=True, timeout=2, check=True).stdout.strip()
        return f"{sha}-dirty" if dirty else sha
    except Exception:
        return ""


def _default_cors_origins() -> list:
    return [o.strip() for o in os.getenv(
        "FIELDPROOF_CORS",
        "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]


def cors_origins() -> list:
    """Allowed browser origins. In production a wildcard is never allowed."""
    origins = _default_cors_origins()
    if ENV == "production":
        origins = [o for o in origins if o not in ("*", "")]
        if not origins:
            raise RuntimeError(
                "FIELDPROOF_CORS must list explicit origins in production")
        if any("*" in o for o in origins):
            raise RuntimeError(
                "wildcard CORS origins are not permitted in production")
    return origins


def validate_production_config() -> list:
    """Startup validation for production. Returns a list of problems;
    an empty list means the configuration is acceptable."""
    problems = []
    if ENV != "production":
        return problems
    if len(API_KEY) < 32:
        problems.append("FIELDPROOF_API_KEY must be set to a strong secret "
                        "(>= 32 chars) in production")
    if not TOKEN_SECRET:
        problems.append("FIELDPROOF_TOKEN_SECRET must be set in production "
                        "(separate from FIELDPROOF_API_KEY)")
    elif TOKEN_SECRET == API_KEY:
        problems.append("FIELDPROOF_TOKEN_SECRET must differ from "
                        "FIELDPROOF_API_KEY")
    if len(TOKEN_SECRET) < 32:
        problems.append("FIELDPROOF_TOKEN_SECRET must be >= 32 chars")
    try:
        cors_origins()
    except RuntimeError as e:
        problems.append(str(e))
    if ALLOW_SELF_REGISTRATION:
        problems.append("FIELDPROOF_ALLOW_SELF_REGISTRATION must be disabled "
                        "in production; public signup is not a permitted "
                        "production registration path")
    if REQUIRE_AUTH0 and not AUTH0_ENABLED:
        problems.append("Auth0 is required but DOMAIN, AUDIENCE "
                        "or CLIENT_ID is missing.")
    return problems


def require_production_config() -> None:
    """Fail closed: refuse to serve when production config is incomplete."""
    problems = validate_production_config()
    if problems:
        raise RuntimeError("FieldProof production configuration invalid: "
                           + "; ".join(problems))


_BUILD_SHA = os.getenv("FIELDPROOF_BUILD_SHA") or _git_revision() or "unknown"
_BUILD_TIME = os.getenv("FIELDPROOF_BUILD_TIME", "")


def build_info() -> dict:
    """Runtime/build identifier recorded on health checks and audit runs."""
    return {"version": APP_VERSION, "build_sha": _BUILD_SHA,
            "build_time": _BUILD_TIME}


def db_path() -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / "fieldproof.db"


def adk_db_path() -> Path:
    """SQLite database backing the persistent ADK session service."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / "adk_sessions.db"


def reference_db_path() -> Path:
    """SQLite database holding imported external biodiversity reference data."""
    REFERENCE_DB.parent.mkdir(parents=True, exist_ok=True)
    return REFERENCE_DB
