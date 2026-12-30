#!/usr/bin/env python3
"""FieldProof backup — consistent snapshot of all persistent state.

Uses store.backup_all(): the SQLite backup API for fieldproof.db and
adk_sessions.db (safe while the app is live), plus project evidence,
run snapshots, review decisions, audit reports and evidence manifests
under the configured PROJECTS/OUTPUT roots.

  python scripts/backup.py [dest-dir]

Environment:
  FIELDPROOF_BACKUP_DIR      default destination (else ./backups)
  FIELDPROOF_BACKUP_PASSPHRASE  when set, the snapshot is encrypted with
                            gpg symmetric encryption (AES256) after copying
  FIELDPROOF_BACKUP_RETENTION keep only the N newest snapshots (0 = keep all)

A backup is only meaningful once verified — run scripts/verify_backup.py
against the produced directory, and scripts/restore.py for restore drills.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fieldproof import store  # noqa: E402
import verify_backup  # noqa: E402


def _encrypt(directory: Path, passphrase: str) -> Path:
    """Symmetrically encrypt the snapshot directory into a .tar.gpg."""
    archive = directory.with_name(directory.name + ".tar")
    subprocess.run(["tar", "-cf", str(archive), "-C",
                    str(directory.parent), directory.name], check=True)
    encrypted = archive.with_suffix(".tar.gpg")
    # Pass the passphrase on stdin (fd 0) so it never appears in the
    # process command line where `ps`/audit logs could expose it.
    subprocess.run(
        ["gpg", "--batch", "--yes", "--pinentry-mode", "loopback",
         "--symmetric", "--cipher-algo", "AES256",
         "--passphrase-fd", "0", "--output", str(encrypted),
         str(archive)],
        input=passphrase + "\n", text=True, check=True)
    archive.unlink()
    shutil.rmtree(directory)
    return encrypted


def _prune(dest_dir: Path, keep: int) -> list[str]:
    """Remove oldest snapshots beyond the retention count."""
    if keep <= 0:
        return []
    snaps = sorted(p for p in dest_dir.iterdir()
                   if p.name.startswith("fieldproof-backup-")
                   or p.name.startswith("fieldproof-backup-"))
    removed = []
    for old in snaps[:-keep]:
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
        removed.append(old.name)
    return removed


def main() -> int:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    dest = Path(sys.argv[1] if len(sys.argv) > 1
                else os.getenv("FIELDPROOF_BACKUP_DIR", "backups"))
    result = store.backup_all(dest)
    target = Path(result["backup_dir"])
    print(f"backup written: {target} ({len(result['files'])} entries)")

    # Verify the snapshot before it is encrypted or shipped anywhere —
    # a corrupt backup must never leave this host.
    problems, counts = verify_backup.verify(target)
    if problems:
        print("backup verification FAILED; refusing to encrypt or keep "
              "the snapshot:")
        for problem in problems:
            print(f"  FAIL  {problem}")
        print(f"unverified snapshot left in place for inspection: {target}")
        return 1
    print(f"backup verified (doc rows: {counts})")

    passphrase = os.getenv("FIELDPROOF_BACKUP_PASSPHRASE", "")
    final = target
    if passphrase:
        final = _encrypt(target, passphrase)
        print(f"encrypted: {final}")

    keep = int(os.getenv("FIELDPROOF_BACKUP_RETENTION", "0"))
    for name in _prune(dest, keep):
        print(f"pruned old snapshot: {name}")

    print("NEXT: verify with  python scripts/verify_backup.py "
          + str(final))
    print("      and schedule restore drills with "
          "python scripts/restore.py --verify-only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
