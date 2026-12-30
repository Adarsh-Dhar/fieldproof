#!/usr/bin/env python3
"""FieldProof off-site backup — encrypted snapshot to S3-compatible storage.

Pipeline: local snapshot (store.backup_all) -> verify (SQLite quick_check +
evidence manifest SHA-256) -> tar -> GPG AES256 (passphrase via stdin) ->
upload -> remote HEAD verification -> prune old remote objects.

Temporary local artefacts are deleted ONLY after the remote object has been
verified; a failed upload or verification leaves them in place for
inspection/retry.

Environment:
  FIELDPROOF_BACKUP_S3_BUCKET        target bucket (required)
  FIELDPROOF_BACKUP_S3_PREFIX        key prefix (default "fieldproof/")
  FIELDPROOF_BACKUP_S3_ENDPOINT_URL  optional S3-compatible endpoint
  AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_DEFAULT_REGION
  FIELDPROOF_BACKUP_PASSPHRASE       GPG passphrase (required)
  FIELDPROOF_BACKUP_RETENTION        remote objects older than this many
                                     days are deleted (0 = keep all;
                                     prefer a bucket lifecycle policy too)
  FIELDPROOF_BACKUP_TMP_DIR          scratch dir (default: system temp)

Install ops deps with:  pip install -r requirements-ops.txt
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fieldproof import store  # noqa: E402
import verify_backup  # noqa: E402


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def create_snapshot(work_dir: Path) -> Path:
    """Take a consistent local snapshot; returns the snapshot directory."""
    work_dir.mkdir(parents=True, exist_ok=True)
    result = store.backup_all(work_dir)
    return Path(result["backup_dir"])


def verify_snapshot(snapshot: Path) -> list[str]:
    """Verify SQLite DBs and evidence-manifest hashes; [] means OK."""
    problems, _counts = verify_backup.verify(snapshot)
    return problems


def archive_and_encrypt(snapshot: Path, passphrase: str,
                        work_dir: Path) -> Path:
    """Tar the snapshot and GPG-encrypt it; returns the .tar.gpg path."""
    archive = work_dir / (snapshot.name + ".tar")
    with tarfile.open(archive, "w") as tar:
        tar.add(snapshot, arcname=snapshot.name)
    encrypted = archive.with_suffix(".tar.gpg")
    subprocess.run(
        ["gpg", "--batch", "--yes", "--pinentry-mode", "loopback",
         "--symmetric", "--cipher-algo", "AES256",
         "--passphrase-fd", "0", "--output", str(encrypted),
         str(archive)],
        input=passphrase + "\n", text=True, check=True)
    archive.unlink()
    return encrypted


def _s3_client(endpoint_url: str | None):
    import boto3
    kwargs = {}
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("s3", **kwargs)


def upload(client, bucket: str, key: str, path: Path) -> None:
    client.upload_file(str(path), bucket, key)


def head_problems(
    client,
    bucket: str,
    key: str,
    path: Path,
) -> list[str]:
    """
    Verify remote backup size and actual SHA-256.

    The remote object is downloaded as a stream into memory
    in bounded chunks. It is never written as an additional
    permanent local file.
    """
    problems = []

    local_size = path.stat().st_size
    local_sha256 = _sha256(path)

    try:
        head = client.head_object(
            Bucket=bucket,
            Key=key,
        )

    except Exception as exc:
        return [f"remote HEAD failed: {exc}"]

    remote_size = head.get("ContentLength")

    if remote_size != local_size:
        return [
            f"remote size {remote_size} != local size {local_size}"
        ]

    try:
        response = client.get_object(
            Bucket=bucket,
            Key=key,
        )

        body = response["Body"]
        remote_hash = hashlib.sha256()
        remote_bytes = 0

        try:
            while True:
                chunk = body.read(8 * 1024 * 1024)

                if not chunk:
                    break

                remote_hash.update(chunk)
                remote_bytes += len(chunk)

        finally:
            body.close()

    except Exception as exc:
        return [f"remote SHA-256 verification failed: {exc}"]

    remote_sha256 = remote_hash.hexdigest()

    if remote_bytes != local_size:
        problems.append(
            f"downloaded remote size {remote_bytes} "
            f"!= local size {local_size}"
        )

    if remote_sha256 != local_sha256:
        problems.append(
            "remote SHA-256 does not match the local archive"
        )

    return problems


def prune_remote(client, bucket: str, prefix: str,
                 retention_days: int, now: float | None = None) -> list[str]:
    """Delete remote backup objects older than the retention window."""
    if retention_days <= 0:
        return []
    now = time.time() if now is None else now
    cutoff = now - retention_days * 86400
    removed = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            if obj.get("LastModified") is None:
                continue
            ts = obj["LastModified"].timestamp()
            if ts < cutoff:
                client.delete_object(Bucket=bucket, Key=obj["Key"])
                removed.append(obj["Key"])
    return removed


def run_backup(*, work_dir: Path | None = None) -> dict:
    """Full off-site backup; returns a summary dict. Raises on failure."""
    bucket = os.getenv("FIELDPROOF_BACKUP_S3_BUCKET", "").strip()
    if not bucket:
        raise RuntimeError("FIELDPROOF_BACKUP_S3_BUCKET is not set")
    passphrase = os.getenv("FIELDPROOF_BACKUP_PASSPHRASE", "")
    if not passphrase:
        raise RuntimeError("FIELDPROOF_BACKUP_PASSPHRASE is not set")
    prefix = os.getenv("FIELDPROOF_BACKUP_S3_PREFIX", "fieldproof/")
    endpoint = os.getenv("FIELDPROOF_BACKUP_S3_ENDPOINT_URL", "").strip() \
        or None
    retention = int(os.getenv("FIELDPROOF_BACKUP_RETENTION", "0"))

    scratch = Path(work_dir) if work_dir else Path(
        tempfile.mkdtemp(prefix="fieldproof-offsite-"))
    own_scratch = work_dir is None
    snapshot = None
    archive = None
    uploaded = False
    try:
        snapshot = create_snapshot(scratch)
        problems = verify_snapshot(snapshot)
        if problems:
            raise RuntimeError(
                "backup verification failed: " + "; ".join(problems))

        archive = archive_and_encrypt(snapshot, passphrase, scratch)
        digest = _sha256(archive)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        key = f"{prefix}fieldproof-backup-{stamp}.tar.gpg"

        client = _s3_client(endpoint)
        upload(client, bucket, key, archive)
        remote_problems = head_problems(client, bucket, key, archive)
        if remote_problems:
            raise RuntimeError(
                "remote verification failed: "
                + "; ".join(remote_problems))
        uploaded = True

        pruned = prune_remote(client, bucket, prefix, retention)
        return {
            "bucket": bucket, "key": key, "sha256": digest,
            "bytes": archive.stat().st_size,
            "timestamp": stamp, "pruned_remote_objects": pruned,
        }
    finally:
        # Temporary artefacts are removed only after a verified upload.
        # On any earlier failure they stay in place for inspection.
        if uploaded:
            if archive is not None and archive.exists():
                archive.unlink()
            if snapshot is not None and snapshot.exists():
                shutil.rmtree(snapshot, ignore_errors=True)
        if own_scratch and scratch.exists():
            # Keep scratch only when it still holds un-uploaded artefacts.
            if not any(scratch.iterdir()):
                shutil.rmtree(scratch, ignore_errors=True)


def main() -> int:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    try:
        summary = run_backup()
    except Exception as exc:  # noqa: BLE001
        print(f"off-site backup FAILED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
