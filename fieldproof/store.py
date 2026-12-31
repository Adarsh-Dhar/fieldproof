"""SQLite storage: one JSON document per (run, kind, id).

Reliability features:
- WAL journal mode for concurrent readers/writers.
- Schema versioning via PRAGMA user_version.
- Explicit transactions for multi-document writes.
- Online backup via the SQLite backup API (safe on a live database).
- Integrity checking (PRAGMA quick_check / integrity_check).
"""
import json
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import config

# Kinds that hold citable evidence. Claim verdicts, findings and challenges may
# only cite IDs that resolve through lookup().
EVIDENCE_KINDS = ("evidence", "page", "observation", "survey", "weather",
                  "pond", "sample", "lab_result", "refuge", "refuge_check",
                  "sett", "sett_check", "nest_box", "tube_check", "reach",
                  "sign", "count", "waterbody", "record", "identification",
                  "territory_mapping", "bait_station", "playback_event",
                  "transect_section", "handling_event",
                  "electrofishing_settings", "edna_subsample", "lab_qc",
                  "sample_effort", "sign_assessment", "holt_check",
                  "fit_patch", "bank_habitat_assessment")

SCHEMA_VERSION = 1

_DDL = [
    "CREATE TABLE IF NOT EXISTS doc(run TEXT, kind TEXT, id TEXT, body TEXT,"
    " PRIMARY KEY(run, kind, id))",
    # One active audit job per project. PRIMARY KEY(project) makes the
    # reservation atomic even across processes/restarts.
    "CREATE TABLE IF NOT EXISTS active_job("
    " project TEXT PRIMARY KEY, api_run_id TEXT NOT NULL,"
    " created_at TEXT NOT NULL)",
]


def _connect(path=None) -> sqlite3.Connection:
    c = sqlite3.connect(str(path or config.db_path()), timeout=30)
    # busy_timeout first: it also governs the journal_mode switch, which
    # needs a brief exclusive lock and fails fast without it.
    c.execute("PRAGMA busy_timeout=30000")
    if c.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
        c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    for stmt in _DDL:
        c.execute(stmt)
    return c


def _db():
    return _connect()


def put(run: str, kind: str, id: str, body) -> None:
    with closing(_db()) as c, c:
        c.execute("INSERT OR REPLACE INTO doc VALUES(?,?,?,?)",
                  (run, kind, id, json.dumps(body, default=str)))


def put_many(items) -> None:
    """Atomically write several (run, kind, id, body) documents.

    `items` is an iterable of tuples; all writes commit or none do.
    """
    with closing(_db()) as c, c:
        for run, kind, id_, body in items:
            c.execute("INSERT OR REPLACE INTO doc VALUES(?,?,?,?)",
                      (run, kind, id_, json.dumps(body, default=str)))


def delete(run: str, kind: str, id: str) -> None:
    with closing(_db()) as c, c:
        c.execute("DELETE FROM doc WHERE run=? AND kind=? AND id=?",
                  (run, kind, id))


def get(run: str, kind: str, id: str):
    with closing(_db()) as c:
        row = c.execute("SELECT body FROM doc WHERE run=? AND kind=? AND id=?",
                        (run, kind, id)).fetchone()
    return json.loads(row[0]) if row else None


def all_(run: str, kind: str) -> dict:
    with closing(_db()) as c:
        rows = c.execute("SELECT id, body FROM doc WHERE run=? AND kind=? ORDER BY id",
                         (run, kind)).fetchall()
    return {i: json.loads(b) for i, b in rows}


def lookup(run: str, id: str):
    """Resolve a citable evidence ID across all evidence-bearing kinds."""
    for kind in EVIDENCE_KINDS:
        doc = get(run, kind, id)
        if doc is not None:
            return doc
    return None


def evidence_ids(run: str) -> set:
    ids = set()
    for kind in EVIDENCE_KINDS:
        ids.update(all_(run, kind))
    return ids


def jobs() -> dict:
    """API-level job records (kind='job', id='job'), keyed by API run id.

    These persist across restarts so the API can recover or report the state
    of audits that were live when the process stopped.
    """
    with closing(_db()) as c:
        rows = c.execute("SELECT run, body FROM doc WHERE kind='job' AND id='job'").fetchall()
    return {r: json.loads(b) for r, b in rows}


def jobs_for_project(project: str) -> dict:
    """API job records belonging to a project, keyed by API run id."""
    return {aid: rec for aid, rec in jobs().items()
            if rec.get("project") == project}


def runs_for_project(project: str) -> list:
    """Run IDs whose project folder matches, oldest first."""
    with closing(_db()) as c:
        rows = c.execute("SELECT run, body FROM doc WHERE kind='meta' AND id='project'"
                         " ORDER BY rowid").fetchall()
    return [r for r, b in rows if json.loads(b).get("folder") == project]


def previous_run(project: str, current: str):
    """Latest approved run of the same project, for re-audit comparison.

    Rejected runs are not a baseline: their findings reflect evidence or
    outcomes a reviewer refused, so diffs must measure progress against the
    last accepted audit.
    """
    with closing(_db()) as c:
        rows = c.execute("SELECT run, body FROM doc WHERE kind='done' ORDER BY rowid DESC").fetchall()
    return next((r for r, b in rows if r != current
                 and json.loads(b).get("project") == project
                 and json.loads(b).get("decision") == "approve"), None)


# ------------------------------------------------------- active job claims ----

def claim_active_job(project: str, api_run_id: str) -> bool:
    """Atomically reserve the single active-audit slot for a project.

    Returns True if the reservation succeeded, False if the project already
    has an active job. The PRIMARY KEY on active_job.project makes this safe
    even under concurrent requests and across process restarts.
    """
    try:
        with closing(_db()) as c, c:
            c.execute(
                "INSERT INTO active_job(project, api_run_id, created_at)"
                " VALUES(?,?,?)",
                (project, api_run_id,
                 time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        return True
    except sqlite3.IntegrityError:
        return False


def release_active_job(api_run_id: str) -> None:
    with closing(_db()) as c, c:
        c.execute("DELETE FROM active_job WHERE api_run_id=?", (api_run_id,))


def active_job_for_project(project: str):
    """(api_run_id, created_at) of the project's active job, or None."""
    with closing(_db()) as c:
        row = c.execute(
            "SELECT api_run_id, created_at FROM active_job WHERE project=?",
            (project,)).fetchone()
    return {"api_run_id": row[0], "created_at": row[1]} if row else None


def stale_active_jobs() -> list:
    """Active-job reservations whose API job record is no longer live.

    Used at startup to clear reservations left behind by a crash between
    reservation and worker completion.
    """
    live = {"starting", "running", "awaiting_approval", "cancelling"}
    out = []
    with closing(_db()) as c:
        rows = c.execute("SELECT project, api_run_id FROM active_job").fetchall()
    for project, api_id in rows:
        rec = jobs().get(api_id) or {}
        if rec.get("status") not in live:
            out.append((project, api_id))
    return out


# ------------------------------------------------------------- backup/restore ----

def backup_db(dest: Path) -> Path:
    """Online backup of the document store using the SQLite backup API.

    Safe to run while the application is live — unlike copying the .db file,
    the backup API produces a consistent snapshot.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = _connect()
    try:
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def restore_db(src: Path, dest: Path) -> Path:
    """Restore a backup into `dest` (the backup API works both ways)."""
    src = Path(src)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(str(src))
    try:
        d = sqlite3.connect(str(dest))
        try:
            s.backup(d)
        finally:
            d.close()
    finally:
        s.close()
    return dest


REFERENCE_BACKUP_FILES = (
    "source_inventory.csv",
    "sources.json",
)
REFERENCE_BACKUP_DIRS = ("reports", "schemas")


def _backup_sqlite_file(src: Path, dest: Path) -> None:
    """Consistent copy of an arbitrary SQLite DB via the backup API."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(str(src))
    try:
        d = sqlite3.connect(str(dest))
        try:
            s.backup(d)
        finally:
            d.close()
    finally:
        s.close()


def backup_reference_data(target: Path) -> list[str]:
    """Snapshot the external biodiversity reference pack.

    Includes the reference SQLite DB (via the backup API), the source
    inventory, dataset manifests, acquisition status reports and licence /
    attribution metadata. Raw third-party payloads under ``raw/`` are NOT
    copied — redistribution rights are not established for every source;
    the manifests record provenance so the pack can be rebuilt.

    Returns the list of written paths (relative to `target`). Returns []
    when no reference database is present (e.g. dev machines) unless
    ``config.REQUIRE_REFERENCE_DATA`` is set, in which case a missing
    database raises — a "successful" backup without required reference
    data would fail restoration anyway.
    """
    import hashlib

    from .biodiversity import db as reference_db

    ref_db = config.REFERENCE_DB
    ref_dir = config.REFERENCE_DATA_DIR
    remote_reference = reference_db.provider() == "turso"
    if remote_reference:
        if not reference_db.remote_configured():
            if config.REQUIRE_REFERENCE_DATA:
                raise RuntimeError(
                    "Required Turso reference database is not configured")
            return []
    elif not ref_db.is_file():
        if config.REQUIRE_REFERENCE_DATA:
            raise RuntimeError(
                "Required biodiversity reference database is missing")
        return []

    root = target / "reference_data"
    root.mkdir(parents=True, exist_ok=True)
    written = []

    db_copy = root / "fieldproof_reference_data.sqlite"
    db_sha = ""
    if remote_reference:
        # The 3+ GB corpus stays in Turso; backups record the provider and
        # metadata only rather than pulling the remote DB onto Railway.
        db_copy = None
    else:
        _backup_sqlite_file(ref_db, db_copy)
        written.append(str(db_copy))
        digest = hashlib.sha256()
        with db_copy.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        db_sha = digest.hexdigest()

    for name in REFERENCE_BACKUP_FILES:
        src = ref_dir / name
        if src.is_file():
            dst = root / name
            shutil.copy2(src, dst)
            written.append(str(dst))

    for dirname in REFERENCE_BACKUP_DIRS:
        src_dir = ref_dir / dirname
        if not src_dir.is_dir():
            continue
        dst_dir = root / dirname
        shutil.copytree(
            src_dir, dst_dir,
            ignore=shutil.ignore_patterns("*.db", "*.db-wal", "*.db-shm"))
        written.append(str(dst_dir))

    manifest = {
        "provider": reference_db.provider(),
        "reference_db": (reference_db.remote_label() if remote_reference
                         else str(db_copy)),
        "reference_db_sha256": db_sha,
        "source_dir": str(ref_dir),
        "files": [str(p) for p in sorted(root.rglob("*")) if p.is_file()],
        "note": ("Remote Turso reference data is queried directly and is "
                 "not copied into local backups. Raw third-party source "
                 "payloads (reference_data/raw/) are intentionally excluded: "
                 "redistribution rights are not established for every "
                 "dataset. Rebuild them with reference_data/download_sources.py "
                 "--all-open, normalize_sources.py and import_into_sqlite.py."
                 if remote_reference else
                 "Raw third-party source payloads (reference_data/raw/) "
                 "are intentionally excluded: redistribution rights are "
                 "not established for every dataset. Rebuild them with "
                 "reference_data/download_sources.py --all-open, "
                 "normalize_sources.py and import_into_sqlite.py."),
    }
    manifest_path = root / "reference_data_backup_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    written.append(str(manifest_path))
    return written


def backup_all(dest_dir: Path) -> dict:
    """Backup fieldproof.db, adk_sessions.db and project evidence dirs.

    Returns a manifest of what was written. Project evidence and run
    snapshots are copied as files (they are immutable once written).
    When a biodiversity reference database is configured it is snapshotted
    under ``reference_data/`` via backup_reference_data().
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    target = dest_dir / f"fieldproof-backup-{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    written = []

    db_backup = target / "fieldproof.db"
    backup_db(db_backup)
    written.append(str(db_backup))

    adk = config.adk_db_path()
    if adk.is_file():
        adk_backup = target / "adk_sessions.db"
        s = sqlite3.connect(str(adk))
        try:
            d = sqlite3.connect(str(adk_backup))
            try:
                s.backup(d)
            finally:
                d.close()
        finally:
            s.close()
        written.append(str(adk_backup))

    for name, src_root in (("projects", config.PROJECTS),
                           ("runs", config.OUTPUT)):
        if not src_root.is_dir():
            continue
        dst_root = target / name
        shutil.copytree(src_root, dst_root, symlinks=True,
                        ignore=shutil.ignore_patterns("*.db", "*.db-wal",
                                                      "*.db-shm"))
        written.append(str(dst_root))

    written.extend(backup_reference_data(target))
    return {"backup_dir": str(target), "files": written}


def quick_check(path=None) -> bool:
    """PRAGMA quick_check on the document store; False on corruption."""
    with closing(_db() if path is None else _connect(path)) as c:
        row = c.execute("PRAGMA quick_check").fetchone()
    return bool(row) and row[0] == "ok"


def schema_version(path=None) -> int:
    with closing(_db() if path is None else _connect(path)) as c:
        return int(c.execute("PRAGMA user_version").fetchone()[0])
