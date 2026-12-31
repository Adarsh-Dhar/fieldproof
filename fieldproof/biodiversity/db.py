"""Paths, seeding and connections for the external reference database.

Layout:
- Packaged pack (read-only, ships in the image/repo):
    <app>/reference_data/{sources.json, schemas/, scripts/,
                          normalized/, fieldproof_reference_data.sqlite}
- Mutable data dir (FIELDPROOF_REFERENCE_DATA_DIR, default: the pack dir
  itself for local dev; /data/reference_data in Docker):
    raw/, normalized/, reports/, fieldproof_reference_data.sqlite

The app seeds the data dir from the packaged pack on first use so a fresh
Docker volume works without a manual copy step. FIELDPROOF_REFERENCE_DB_MODE
can switch reads to a remote Turso/libsql database for large hosted packs.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from .. import config

APP_ROOT = Path(__file__).resolve().parents[2]
PACKAGED_PACK = APP_ROOT / "reference_data"

# Seeding copies only what the runtime needs: manifest, schemas, pack
# scripts, the packaged starter DB (when shipped) and the small preview
# CSVs used as normalizer fallbacks. raw/ downloads, generated normalized
# outputs, reports/ and the mutable SQLite DB are operator-managed and can
# be gigabytes — they are never copied.
_SEED_FILES = ("sources.json", "fieldproof_reference_data.sqlite")
_SEED_DIRS = ("schemas", "adapters")
_SEED_NORMALIZED = ("reference_records_preview.csv",
                    "nwbs_bat_metrics_preview_source_rows.csv")


class _RemoteRow:
    """sqlite3.Row-shaped mapping over a remote cursor's tuple rows."""

    __slots__ = ("_values", "_names", "_index")

    def __init__(self, values, names):
        self._values = tuple(values)
        self._names = tuple(names)
        self._index = {name: i for i, name in enumerate(names)}

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        try:
            return self._values[self._index[key]]
        except KeyError:
            raise KeyError(key) from None

    def keys(self):
        return list(self._names)

    def __contains__(self, key):
        return key in self._index

    def __len__(self):
        return len(self._values)


class _RemoteCursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self._names = tuple(
            column[0] for column in (cursor.description or ()))

    @property
    def column_names(self):
        return list(self._names)

    def _wrap(self, row):
        if row is None:
            return None
        return _RemoteRow(row, self._names)

    def fetchone(self):
        return self._wrap(self._cursor.fetchone())

    def fetchmany(self, size=None):
        if size is None:
            return [self._wrap(row) for row in self._cursor.fetchmany()]
        return [self._wrap(row) for row in self._cursor.fetchmany(size)]

    def fetchall(self):
        return [self._wrap(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())

    def close(self):
        self._cursor.close()


class _RemoteConnection:
    """DB-API-ish read connection for a remote libsql/Turso database."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, parameters=()):
        return _RemoteCursor(self._conn.execute(sql, parameters))

    def executemany(self, sql, seq_of_parameters):
        return _RemoteCursor(
            self._conn.executemany(sql, seq_of_parameters))

    def table_columns(self, table):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
            raise ValueError(f"unsafe table name: {table}")
        cursor = self._conn.execute(f'SELECT * FROM "{table}" LIMIT 0')
        return [column[0] for column in (cursor.description or ())]

    def close(self):
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def provider() -> str:
    return "turso" if config.REFERENCE_DB_MODE == "turso" else "local"


def remote_configured() -> bool:
    return bool(config.TURSO_DATABASE_URL and config.TURSO_AUTH_TOKEN)


def remote_label() -> str:
    """Non-secret remote endpoint label for status output."""
    url = config.TURSO_DATABASE_URL
    if not url:
        return "turso"
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
        return f"{parts.scheme}://{host}" if host else "turso"
    except ValueError:
        return "turso"


def _connect_turso():
    if not config.TURSO_DATABASE_URL:
        raise RuntimeError("TURSO_DATABASE_URL is not configured")
    if not config.TURSO_AUTH_TOKEN:
        raise RuntimeError("TURSO_AUTH_TOKEN is not configured")
    import libsql
    conn = libsql.connect(
        config.TURSO_DATABASE_URL,
        auth_token=config.TURSO_AUTH_TOKEN,
        timeout=30,
    )
    return _RemoteConnection(conn)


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
    if provider() == "turso":
        return False
    target = data_dir()
    if not PACKAGED_PACK.is_dir():
        return False
    # An explicitly configured/present DB means the operator already manages
    # reference data — seeding the data dir would be pointless.
    if db_path().is_file():
        return False
    has_content = target.is_dir() and any(target.iterdir())
    if has_content:
        return False
    target.mkdir(parents=True, exist_ok=True)
    for name in _SEED_FILES:
        src = PACKAGED_PACK / name
        if src.is_file():
            shutil.copy2(src, target / name)
    for dirname in _SEED_DIRS:
        src = PACKAGED_PACK / dirname
        if src.is_dir():
            shutil.copytree(src, target / dirname, dirs_exist_ok=True)
    for script in PACKAGED_PACK.glob("*.py"):
        shutil.copy2(script, target / script.name)
    norm_src = PACKAGED_PACK / "normalized"
    if norm_src.is_dir():
        norm_dst = target / "normalized"
        norm_dst.mkdir(exist_ok=True)
        for name in _SEED_NORMALIZED:
            f = norm_src / name
            if f.is_file():
                shutil.copy2(f, norm_dst / name)
    return True


def db_ready() -> bool:
    """True when a usable reference DB exists (remote or local file)."""
    if provider() == "turso":
        return remote_configured()
    path = db_path()
    if not path.is_file():
        path = packaged_db_path()
    return path.is_file()


def effective_db_path() -> Path:
    """The DB we actually read: configured path, else the packaged starter."""
    path = db_path()
    return path if path.is_file() else packaged_db_path()


def connect(readonly: bool = True):
    """Open the reference DB. Read-only by default; import paths pass False."""
    if provider() == "turso":
        if not readonly:
            raise PermissionError(
                "The Turso reference database is read-only")
        return _connect_turso()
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
