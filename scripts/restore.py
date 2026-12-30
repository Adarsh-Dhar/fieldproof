#!/usr/bin/env python3
"""Restore a FieldProof backup into a target environment.

Restores fieldproof.db / adk_sessions.db via the SQLite backup API and
copies the projects/runs trees back. ALWAYS restore into a separate
environment or directory first — never over a live deployment.

  python scripts/restore.py <backup-dir> [--target OUTPUT_DIR]
  python scripts/restore.py <backup-dir> --verify-only

--verify-only runs scripts/verify_backup.py checks against the snapshot
without writing anything (the monthly restore-drill check).

After restoring, verify: project count, user count, audit-run count,
evidence-file hashes, approval history, session revocation state and
report availability — see ops/DEPLOY.md "Backup & restore".
"""
from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fieldproof import config, store  # noqa: E402


def _restore_sqlite(src: Path, dest: Path) -> None:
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


def restore(snapshot: Path, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    restored = []

    src_db = snapshot / "fieldproof.db"
    if src_db.is_file():
        _restore_sqlite(src_db, output_dir / "fieldproof.db")
        restored.append("fieldproof.db")

    src_adk = snapshot / "adk_sessions.db"
    if src_adk.is_file():
        _restore_sqlite(src_adk, output_dir / "adk_sessions.db")
        restored.append("adk_sessions.db")

    for name in ("projects", "runs", "reference_data"):
        src_root = snapshot / name
        if not src_root.is_dir():
            continue
        dst_root = output_dir / name
        if dst_root.exists():
            shutil.rmtree(dst_root)
        shutil.copytree(src_root, dst_root, symlinks=True)
        restored.append(f"{name}/")
    return {"restored": restored, "output_dir": str(output_dir)}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if "-h" in flags or "--help" in flags:
        print(__doc__)
        return 0
    if not args:
        print(__doc__)
        return 2
    snapshot = Path(args[0])

    if "--verify-only" in flags:
        return subprocess.call(
            [sys.executable,
             str(Path(__file__).resolve().parent / "verify_backup.py"),
             str(snapshot)])

    target = Path(args[1]) if len(args) > 1 else Path("restore-target")
    if target.resolve() == config.OUTPUT.resolve() or \
            target.resolve() == config.PROJECTS.resolve():
        print("refusing to restore over the live data directories; "
              "choose a separate target")
        return 2
    result = restore(snapshot, target)
    print(f"restored {len(result['restored'])} entr(ies) -> "
          f"{result['output_dir']}")
    for r in result["restored"]:
        print(f"  {r}")
    print("verify the restore before relying on it "
          "(ops/DEPLOY.md 'Backup & restore').")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
