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
# Hard cap per agent call. A hung upstream request (e.g. a stalled streaming
# response after a 503) must become a retryable failure, not an infinite wait.
AGENT_TIMEOUT = float(os.getenv("FIELDPROOF_AGENT_TIMEOUT", "300"))
# Minimum seconds between LLM agent calls. Free-tier Gemini keys allow only
# ~10-15 requests/minute; without pacing, parallel check nodes burst past it
# and agents fail even with retries. 0 disables pacing.
AGENT_MIN_INTERVAL = float(os.getenv("FIELDPROOF_AGENT_MIN_INTERVAL", "0"))
MAX_FILE_BYTES = int(os.getenv("FIELDPROOF_MAX_FILE_MB", "50")) * 1024 * 1024
# API server settings (fieldproof.api)
API_KEY = os.getenv("FIELDPROOF_API_KEY", "")
TOKEN_TTL_SECONDS = int(os.getenv("FIELDPROOF_TOKEN_TTL_HOURS", "12")) * 3600
RATE_LIMIT_PER_MIN = int(os.getenv("FIELDPROOF_RATE_LIMIT", "300"))
UPLOAD_RATE_LIMIT_PER_MIN = int(os.getenv("FIELDPROOF_UPLOAD_RATE_LIMIT", "120"))
TIMEZONE = "Europe/London"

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
