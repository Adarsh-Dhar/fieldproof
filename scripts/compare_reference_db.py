#!/usr/bin/env python3
"""Compare the local biodiversity reference SQLite DB with Turso.

Read-only check for migrations: verifies the key table schemas, dataset
registry IDs and record counts match between the local file and the remote
libsql/Turso database. Never prints credentials.

  python scripts/compare_reference_db.py \
      --local reference_data/fieldproof_reference_data.sqlite \
      --remote-url libsql://your-db.turso.io

TURSO_AUTH_TOKEN is read from the environment when --remote-token is omitted.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fieldproof import config  # noqa: E402
from fieldproof.biodiversity import db as bio_db  # noqa: E402

TABLES = ("external_reference_datasets", "external_reference_records")


def _columns(conn, table: str) -> list[str]:
    if hasattr(conn, "table_columns"):
        return conn.table_columns(table)
    cur = conn.execute(f'SELECT * FROM "{table}" LIMIT 0')
    return [column[0] for column in (cur.description or ())]


def _count(conn, sql: str) -> int:
    return conn.execute(sql).fetchone()[0]


def _dataset_ids(conn) -> list[str]:
    return [row[0] for row in conn.execute(
        "SELECT source_id FROM external_reference_datasets "
        "ORDER BY source_id")]


def _snapshot(conn, label: str) -> dict:
    out = {"provider": label, "tables": {}, "counts": {}}
    for table in TABLES:
        out["tables"][table] = _columns(conn, table)
    out["counts"] = {
        "datasets": _count(conn, "SELECT COUNT(*) FROM external_reference_datasets"),
        "records": _count(conn, "SELECT COUNT(*) FROM external_reference_records"),
        "preview_records": _count(
            conn, "SELECT COUNT(*) FROM external_reference_records "
                  "WHERE is_preview_record=1"),
    }
    out["dataset_ids"] = _dataset_ids(conn)
    return out


def _remote_connection(args):
    if args.remote_url:
        config.TURSO_DATABASE_URL = args.remote_url
    if args.remote_token:
        config.TURSO_AUTH_TOKEN = args.remote_token
    if not config.TURSO_DATABASE_URL:
        raise SystemExit("remote URL missing: pass --remote-url or set TURSO_DATABASE_URL")
    if not config.TURSO_AUTH_TOKEN:
        raise SystemExit("remote token missing: pass --remote-token or set TURSO_AUTH_TOKEN")
    return bio_db._connect_turso()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", default="reference_data/fieldproof_reference_data.sqlite")
    parser.add_argument("--remote-url", default="")
    parser.add_argument("--remote-token", default="")
    args = parser.parse_args()

    local_path = Path(args.local).resolve()
    if not local_path.is_file():
        raise SystemExit(f"local reference DB not found: {local_path}")

    local = sqlite3.connect(f"file:{local_path}?mode=ro", uri=True)
    remote = _remote_connection(args)
    try:
        local_snap = _snapshot(local, "local")
        remote_snap = _snapshot(remote, "turso")
    finally:
        remote.close()
        local.close()

    schema_match = all(
        local_snap["tables"][table] == remote_snap["tables"][table]
        for table in TABLES)
    counts_match = local_snap["counts"] == remote_snap["counts"]
    datasets_match = local_snap["dataset_ids"] == remote_snap["dataset_ids"]
    result = {
        "ok": bool(schema_match and counts_match and datasets_match),
        "schema_match": schema_match,
        "counts_match": counts_match,
        "dataset_ids_match": datasets_match,
        "local": local_snap,
        "remote": remote_snap,
    }
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
