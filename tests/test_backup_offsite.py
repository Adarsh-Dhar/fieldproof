"""Off-site backup: verification gates upload; temp data survives failures."""
import io
import json
from pathlib import Path

import pytest

from fieldproof import config
from scripts import backup_offsite as bo


class FakeS3:
    def __init__(self, fail_upload=False, wrong_size=False):
        self.objects = {}
        self.fail_upload = fail_upload
        self.wrong_size = wrong_size

    def upload_file(self, filename, bucket, key):
        if self.fail_upload:
            raise RuntimeError("simulated upload failure")
        data = Path(filename).read_bytes()
        self.objects[key] = data

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise RuntimeError("404")
        size = len(self.objects[Key])
        if self.wrong_size:
            size += 1
        return {"ContentLength": size}

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise RuntimeError("404")
        return {"Body": io.BytesIO(self.objects[Key])}


@pytest.fixture()
def backup_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects" / "proj-a").mkdir(parents=True)
    (tmp_path / "projects" / "proj-a" / "evidence.txt").write_text("obs")
    (tmp_path / "runs").mkdir(parents=True)
    (tmp_path / "runs" / "run-1").mkdir()
    (tmp_path / "runs" / "run-1" / "report.md").write_text("report")
    monkeypatch.setenv("FIELDPROOF_BACKUP_S3_BUCKET", "test-bucket")
    monkeypatch.setenv("FIELDPROOF_BACKUP_S3_PREFIX", "fieldproof/")
    monkeypatch.setenv("FIELDPROOF_BACKUP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("FIELDPROOF_BACKUP_RETENTION", "0")
    monkeypatch.setattr(bo, "_s3_client", lambda endpoint: FakeS3())
    # Skip real GPG: produce a deterministic stand-in archive.
    monkeypatch.setattr(
        bo, "archive_and_encrypt",
        lambda snapshot, passphrase, work_dir: _fake_archive(
            snapshot, work_dir))
    return tmp_path


def _fake_archive(snapshot: Path, work_dir: Path) -> Path:
    out = work_dir / (snapshot.name + ".tar.gpg")
    out.write_bytes(b"encrypted-" + snapshot.name.encode())
    return out


def test_failed_verification_never_uploads(backup_env, monkeypatch):
    uploads = []

    class SpyS3(FakeS3):
        def upload_file(self, *a, **k):
            uploads.append(a)

    monkeypatch.setattr(bo, "_s3_client", lambda endpoint: SpyS3())
    monkeypatch.setattr(bo, "verify_snapshot",
                        lambda snapshot: ["fieldproof.db failed quick_check"])
    work = backup_env / "work"
    with pytest.raises(RuntimeError, match="verification failed"):
        bo.run_backup(work_dir=work)
    assert uploads == []


def test_failed_upload_keeps_temporary_files(backup_env):
    class FailS3(FakeS3):
        def upload_file(self, *a, **k):
            raise RuntimeError("network down")

    import scripts.backup_offsite as mod
    orig = mod._s3_client
    mod._s3_client = lambda endpoint: FailS3()
    try:
        work = backup_env / "work"
        with pytest.raises(RuntimeError, match="network down"):
            bo.run_backup(work_dir=work)
        # Snapshot dir and encrypted archive must still exist for retry.
        leftovers = list(work.rglob("*.tar.gpg")) + [
            p for p in work.iterdir() if p.is_dir()]
        assert leftovers, "temporary backup data was deleted prematurely"
    finally:
        mod._s3_client = orig


def test_failed_remote_head_keeps_temporary_files(backup_env, monkeypatch):
    class BadHeadS3(FakeS3):
        def head_object(self, Bucket, Key):
            return {"ContentLength": 1}  # wrong size

    monkeypatch.setattr(bo, "_s3_client", lambda endpoint: BadHeadS3())
    work = backup_env / "work"
    with pytest.raises(RuntimeError, match="remote verification failed"):
        bo.run_backup(work_dir=work)
    assert list(work.rglob("*.tar.gpg"))


def test_successful_backup_uploads_and_cleans_up(backup_env):
    work = backup_env / "work"
    summary = bo.run_backup(work_dir=work)
    assert summary["bucket"] == "test-bucket"
    assert summary["key"].startswith("fieldproof/fieldproof-backup-")
    assert summary["sha256"]
    # Temp artefacts removed only after remote verification.
    assert not list(work.rglob("*.tar.gpg"))
    assert not [p for p in work.iterdir() if p.is_dir()]


def test_remote_same_size_wrong_content_fails(
    backup_env, monkeypatch
):
    class CorruptS3(FakeS3):
        def get_object(self, Bucket, Key):
            data = self.objects[Key]

            # Alter the bytes without changing the length.
            corrupted = (
                bytes([data[0] ^ 1]) + data[1:]
            )

            return {
                "Body": io.BytesIO(corrupted)
            }

    monkeypatch.setattr(
        bo,
        "_s3_client",
        lambda endpoint: CorruptS3(),
    )

    with pytest.raises(
        RuntimeError,
        match="remote verification failed",
    ):
        bo.run_backup(
            work_dir=backup_env / "work"
        )


def test_missing_bucket_fails_fast(backup_env, monkeypatch):
    monkeypatch.delenv("FIELDPROOF_BACKUP_S3_BUCKET")
    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        bo.run_backup(work_dir=backup_env / "work")


def test_prune_remote_deletes_only_old_objects():
    from datetime import datetime, timedelta, timezone

    class PagedS3(FakeS3):
        def get_paginator(self, name):
            assert name == "list_objects_v2"
            old = datetime.now(timezone.utc) - timedelta(days=40)
            new = datetime.now(timezone.utc)

            class _Paginator:
                def paginate(self, **kw):
                    return iter([{"Contents": [
                        {"Key": "fieldproof/old.tar.gpg",
                         "LastModified": old},
                        {"Key": "fieldproof/new.tar.gpg",
                         "LastModified": new},
                    ]}])
            return _Paginator()

        def delete_object(self, Bucket, Key):
            self.deleted = getattr(self, "deleted", []) + [Key]

    client = PagedS3()
    removed = bo.prune_remote(client, "b", "fieldproof/", 30)
    assert removed == ["fieldproof/old.tar.gpg"]
    assert client.deleted == ["fieldproof/old.tar.gpg"]


def test_summary_is_json_serialisable(backup_env):
    summary = bo.run_backup(work_dir=backup_env / "work")
    json.dumps(summary)
