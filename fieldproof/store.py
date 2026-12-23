"""SQLite storage: one JSON document per (run, kind, id)."""
import json
import sqlite3
from contextlib import closing

from . import config

# Kinds that hold citable evidence. Claim verdicts, findings and challenges may
# only cite IDs that resolve through lookup().
EVIDENCE_KINDS = ("evidence", "page", "observation", "survey", "weather")


def _db():
    c = sqlite3.connect(config.db_path(), timeout=30)
    c.execute("CREATE TABLE IF NOT EXISTS doc(run TEXT, kind TEXT, id TEXT, body TEXT,"
              " PRIMARY KEY(run, kind, id))")
    return c


def put(run: str, kind: str, id: str, body) -> None:
    with closing(_db()) as c, c:
        c.execute("INSERT OR REPLACE INTO doc VALUES(?,?,?,?)",
                  (run, kind, id, json.dumps(body, default=str)))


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
