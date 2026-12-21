import os
from pathlib import Path

MODEL = os.getenv("FIELDPROOF_MODEL", "gemini-flash-latest")
PROJECTS = Path(os.getenv("FIELDPROOF_PROJECTS", "demo/projects")).resolve()
OUTPUT = Path(os.getenv("FIELDPROOF_OUTPUT", "runs")).resolve()
RULEBOOK = Path(os.getenv("FIELDPROOF_RULEBOOK", Path(__file__).with_name("rules.yaml"))).resolve()
USE_GBIF = os.getenv("FIELDPROOF_GBIF", "0") == "1"
MAX_REVIEW_ROUNDS = 2
AGENT_RETRIES = 2
MAX_FILE_BYTES = int(os.getenv("FIELDPROOF_MAX_FILE_MB", "50")) * 1024 * 1024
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


def db_path() -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / "fieldproof.db"
