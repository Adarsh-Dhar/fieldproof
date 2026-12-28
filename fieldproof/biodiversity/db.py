"""Paths, seeding and connections for the external reference database.

Layout:
- Packaged pack (read-only, ships in the image/repo):
    <app>/reference_data/{sources.json, schemas/, scripts/,
                          normalized/, fieldproof_reference_data.sqlite}
- Mutable data dir (FIELDPROOF_REFERENCE_DATA_DIR, default: the pack dir
  itself for local dev; /data/reference_data in Docker):
    raw/, normalized/, reports/, fieldproof_reference_data.sqlite

The app seeds the data dir from the packaged pack on first use so a fresh
Docker volume works without a manual copy step.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from .. import config

APP_ROOT = Path(__file__).resolve().parents[2]
PACKAGED_PACK = APP_ROOT / "reference_data"

# Directories/files copied when seeding the mutable data dir. raw/ downloads
# are large and operator-managed; reports/ are regenerated.
_SEED_IGNORE = shutil.ignore_patterns(
    "raw", "reports", "__pycache__", "*.pyc", ".DS_Store")


def data_dir() -> Path:
    return config.REFERENCE_DATA_DIR


def db_path() -> Path:
    return config.reference_db_path()


def packaged_db_path() -> Path:
    return PACKAGED_PACK / "fieldproof_reference_data.sqlite"


def manifest_path() -> Path:
    """sources.json: prefer the mutable copy, fall back to the packaged one."""
    for candidate in (data_dir() / "sources.json",
                      PACKAGED_PACK / "sources.json"):
        if candidate.is_file():
            return candidate
    return data_dir() / "sources.json"


def seed_if_needed() -> bool:
    """Copy the packaged pack into the data dir when it is missing/empty.

    Returns True when a seed copy happened. Never overwrites an existing
    data dir — operator-managed content always wins.
    """
    target = data_dir()
    if not PACKAGED_PACK.is_dir():
        return False
    has_content = target.is_dir() and any(target.iterdir())
    if has_content:
        return False
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(PACKAGED_PACK, target, dirs_exist_ok=True,
                    ignore=_SEED_IGNORE)
    return True


def db_ready() -> bool:
    """True when a usable reference DB exists (data dir or packaged)."""
    path = db_path()
    if not path.is_file():
        path = packaged_db_path()
    return path.is_file()


def effective_db_path() -> Path:
    """The DB we actually read: configured path, else the packaged starter."""
    path = db_path()
    return path if path.is_file() else packaged_db_path()


def connect(readonly: bool = True) -> sqlite3.Connection:
    """Open the reference DB. Read-only by default; import paths pass False."""
    path = effective_db_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"Reference database not found: {path}. Run the reference-data "
            "import (POST /biodiversity/import) or ship "
            "reference_data/fieldproof_reference_data.sqlite.")
    if readonly:
        uri = f"file:{path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30)
    else:
        conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def manifest() -> dict:
    """Load sources.json; returns {"sources": [...]} or empty on failure."""
    path = manifest_path()
    if not path.is_file():
        return {"sources": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sources": []}


def source_by_id(source_id: str) -> dict | None:
    for src in manifest().get("sources", []):
        if src.get("id") == source_id:
            return src
    return None
