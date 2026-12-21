import os
from pathlib import Path

MODEL = os.getenv("FIELDPROOF_MODEL", "gemini-flash-latest")
PROJECTS = Path(os.getenv("FIELDPROOF_PROJECTS", "demo/projects")).resolve()
OUTPUT = Path(os.getenv("FIELDPROOF_OUTPUT", "runs")).resolve()
USE_GBIF = os.getenv("FIELDPROOF_GBIF", "0") == "1"
MAX_REVIEW_ROUNDS = 2
AGENT_RETRIES = 2
RULES = Path(__file__).with_name("rules.yaml")


def db_path() -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / "fieldproof.db"
