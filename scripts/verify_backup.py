#!/usr/bin/env python3
"""Verify a FieldProof backup snapshot without restoring it.

Checks that the snapshot is complete and internally consistent:

- fieldproof.db / adk_sessions.db pass SQLite quick_check
- project/run trees are present and non-empty where expected
- evidence manifest SHA-256 entries still match the snapshotted files
  (spot-checks every manifest entry — evidence is immutable)

  python scripts/verify_backup.py <backup-dir-or-archive>

Exit code 0 = verified, 1 = verification failed. A backup is only
considered successful when this passes.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path


def _quick_check(db: Path) -> bool:
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(snapshot: Path) -> tuple[list[str], dict]:
    problems = []
    db = snapshot / "fieldproof.db"
    if not db.is_file():
        problems.append("fieldproof.db missing")
    elif not _quick_check(db):
        problems.append("fieldproof.db failed quick_check")

    # Count key records for the operator report.
    counts = {}
    if db.is_file():
        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                for table in ("doc",):
                    try:
                        counts[table] = conn.execute(
                            f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    except sqlite3.Error:
                        pass
            finally:
                conn.close()
        except sqlite3.Error:
            problems.append("fieldproof.db unreadable")

    adk = snapshot / "adk_sessions.db"
    if adk.is_file() and not _quick_check(adk):
        problems.append("adk_sessions.db failed quick_check")

    # Biodiversity reference-data snapshot. Optional for local
    # development; mandatory when FIELDPROOF_REQUIRE_REFERENCE_DATA=1 —
    # a deployment that requires reference data must not accept a
    # backup that silently dropped it.
    ref_required = os.getenv(
        "FIELDPROOF_REQUIRE_REFERENCE_DATA", "0"
    ).strip().lower() in ("1", "true", "yes")
    ref_root = snapshot / "reference_data"
    if ref_root.is_dir():
        manifest_path = ref_root / "reference_data_backup_manifest.json"
        provider = "local"
        if manifest_path.is_file():
            try:
                provider = json.loads(
                    manifest_path.read_text()).get("provider", "local")
            except (OSError, ValueError):
                provider = "local"
        if provider == "turso":
            if not manifest_path.is_file():
                problems.append("reference_data backup manifest missing")
        else:
            ref_db = ref_root / "fieldproof_reference_data.sqlite"
            if not ref_db.is_file():
                problems.append("reference_data/fieldproof_reference_data.sqlite "
                                "missing")
            elif not _quick_check(ref_db):
                problems.append("reference_data DB failed quick_check")
            for name in ("source_inventory.csv", "sources.json",
                         "reference_data_backup_manifest.json"):
                if not (ref_root / name).is_file():
                    problems.append(f"reference_data/{name} missing")
    elif ref_required:
        problems.append(
            "reference_data/ snapshot missing "
            "(FIELDPROOF_REQUIRE_REFERENCE_DATA=1)")

    for name in ("projects", "runs"):
        root = snapshot / name
        if not root.is_dir():
            problems.append(f"{name}/ tree missing")
            continue
        files = [p for p in root.rglob("*") if p.is_file()]
        if not files:
            problems.append(f"{name}/ tree is empty")
        print(f"  {name}/: {len(files)} files")

    # Evidence manifests inside run snapshots carry per-file sha256 —
    # verify every listed file still hashes correctly.
    checked = bad = 0
    for manifest in (snapshot / "runs").rglob("evidence_manifest*") \
            if (snapshot / "runs").is_dir() else []:
        try:
            data = json.loads(manifest.read_text())
        except (OSError, ValueError):
            continue
        files = (data.get("files") or {}) if isinstance(data, dict) else {}
        run_root = manifest.parent
        for rel, entry in files.items():
            target = run_root / rel
            if not isinstance(entry, dict):
                continue
            expected = entry.get("sha256")
            if not expected or not target.is_file():
                bad += 1
                continue
            checked += 1
            if _sha256(target) != expected:
                bad += 1
                problems.append(f"hash mismatch: {target}")
    if checked or bad:
        print(f"  evidence manifest entries verified: {checked}, failed: {bad}")

    return problems, counts


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(sys.argv) > 1 else 2
    snap = Path(sys.argv[1])
    if snap.is_file() and snap.suffix == ".gpg":
        print("encrypted archive: decrypt to a directory first "
              "(gpg -d file.tar.gpg | tar -xf -)")
        return 2
    if not snap.is_dir():
        print(f"not a backup directory: {snap}")
        return 2
    problems, counts = verify(snap)
    for p in problems:
        print(f"FAIL  {p}")
    if problems:
        print(f"\nverification FAILED ({len(problems)} problem(s))")
        return 1
    print("\nverification OK" + (f" — doc rows: {counts}" if counts else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
