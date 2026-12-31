#!/usr/bin/env python3
"""Build the reference-DB search indexes used by fast text filtering.

Creates the trigram FTS5 index (extref_text_fts) over the free-text filter
columns and the btree indexes for equality filters, then rebuilds the FTS
index from external_reference_records. Without these, substring and
unindexed-equality queries on the remote Turso database take minutes.

Local SQLite:

  python scripts/build_reference_search_index.py \
      --local reference_data/fieldproof_reference_data.sqlite

Remote Turso (needs a READ-WRITE token, not the app's read-only one):

  TURSO_AUTH_TOKEN=<rw-token> python scripts/build_reference_search_index.py \
      --remote-url libsql://your-db.turso.io
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fieldproof import config  # noqa: E402
from fieldproof.biodiversity import db as bio_db  # noqa: E402

FTS_DDL = """
CREATE VIRTUAL TABLE IF NOT EXISTS extref_text_fts USING fts5(
  scientific_name, common_name, taxon_group, source_provider,
  content='external_reference_records', content_rowid='rowid',
  tokenize='trigram')
"""

INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_extref_occurrence_status "
    "ON external_reference_records(occurrence_status)",
    "CREATE INDEX IF NOT EXISTS idx_extref_record_kind "
    "ON external_reference_records(record_kind)",
    "CREATE INDEX IF NOT EXISTS idx_extref_verification_status "
    "ON external_reference_records(verification_status)",
    "CREATE INDEX IF NOT EXISTS idx_extref_spatial_resolution "
    "ON external_reference_records(spatial_resolution_m)",
)


def _commit(conn) -> None:
    """Commit when the connection supports it. Remote libsql connections
    autocommit each statement; local sqlite3 connections need explicit
    commits so the long FTS rebuild does not sit inside one giant
    transaction with the DDL."""
    commit = getattr(conn, "commit", None)
    if callable(commit):
        commit()


def _build(conn) -> None:
    conn.execute(FTS_DDL)
    for ddl in INDEX_DDL:
        conn.execute(ddl)
    _commit(conn)
    started = time.time()
    conn.execute(
        "INSERT INTO extref_text_fts(extref_text_fts) VALUES('rebuild')")
    _commit(conn)
    count = conn.execute("SELECT COUNT(*) FROM extref_text_fts").fetchone()[0]
    print(f"extref_text_fts rebuilt: {count} rows in "
          f"{time.time() - started:.1f}s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", default="",
                        help="path to a local SQLite reference DB")
    parser.add_argument("--remote-url", default="")
    parser.add_argument("--remote-token", default="")
    args = parser.parse_args()

    if args.local:
        path = Path(args.local).resolve()
        if not path.is_file():
            raise SystemExit(f"local reference DB not found: {path}")
        conn = sqlite3.connect(str(path), timeout=300)
        try:
            _build(conn)
            conn.commit()
        finally:
            conn.close()
        return 0

    if args.remote_url:
        config.TURSO_DATABASE_URL = args.remote_url
    if args.remote_token:
        config.TURSO_AUTH_TOKEN = args.remote_token
    if not config.TURSO_DATABASE_URL or not config.TURSO_AUTH_TOKEN:
        raise SystemExit("remote URL/token missing: pass --remote-url/"
                         "--remote-token or set TURSO_DATABASE_URL/"
                         "TURSO_AUTH_TOKEN")
    with bio_db._connect_turso() as conn:
        _build(conn)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
