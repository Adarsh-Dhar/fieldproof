"""SQLite storage: one JSON document per (run, kind, id)."""
import json
import sqlite3
from contextlib import closing

from . import config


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


def previous_run(project: str, current: str):
    """Latest completed run of the same project, for re-audit comparison."""
    with closing(_db()) as c:
        rows = c.execute("SELECT run, body FROM doc WHERE kind='done' ORDER BY rowid DESC").fetchall()
    return next((r for r, b in rows if r != current and json.loads(b)["project"] == project), None)
