"""Biodiversity reference-data inclusion in backups, verification, restore."""
import json
import sqlite3
from pathlib import Path

import pytest

from fieldproof import config, store
from scripts import restore as restore_mod
from scripts import verify_backup


@pytest.fixture()
def ref_pack(tmp_path, monkeypatch):
    """A minimal populated reference-data pack."""
    ref_dir = tmp_path / "refdata"
    (ref_dir / "reports").mkdir(parents=True)
    (ref_dir / "schemas").mkdir(parents=True)
    db_path = ref_dir / "fieldproof_reference_data.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t(v) VALUES ('record-1')")
    conn.commit()
    conn.close()
    (ref_dir / "source_inventory.csv").write_text(
        "source_id,title\ns1,Dataset One\n")
    (ref_dir / "sources.json").write_text(json.dumps({"sources": ["s1"]}))
    (ref_dir / "reports" / "data_acquisition_status.json").write_text(
        json.dumps({"status": "complete"}))
    (ref_dir / "reports" / "access_ledger.json").write_text(
        json.dumps({"licences": ["CC BY 4.0"]}))
    (ref_dir / "schemas" / "external_reference_record.schema.json") \
        .write_text("{}")
    # Raw third-party payloads must NOT be backed up.
    (ref_dir / "raw").mkdir()
    (ref_dir / "raw" / "big_download.csv").write_text("x" * 100)

    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", ref_dir)
    monkeypatch.setattr(config, "REFERENCE_DB", db_path)
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects").mkdir()
    (tmp_path / "runs").mkdir()
    (tmp_path / "projects" / "e.txt").write_text("evidence")
    (tmp_path / "runs" / "r.txt").write_text("run")
    return ref_dir


def test_backup_all_includes_reference_pack(ref_pack, tmp_path):
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    ref = snap / "reference_data"
    assert (ref / "fieldproof_reference_data.sqlite").is_file()
    assert (ref / "source_inventory.csv").is_file()
    assert (ref / "sources.json").is_file()
    assert (ref / "reports" / "data_acquisition_status.json").is_file()
    assert (ref / "reports" / "access_ledger.json").is_file()
    assert (ref / "schemas"
            / "external_reference_record.schema.json").is_file()
    # Licence/attribution metadata and a manifest are present.
    manifest = json.loads(
        (ref / "reference_data_backup_manifest.json").read_text())
    assert manifest["reference_db_sha256"]
    # Raw third-party payloads are never redistributed in backups.
    assert not (ref / "raw").exists()


def test_reference_db_backup_is_consistent(ref_pack, tmp_path):
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    db = snap / "reference_data" / "fieldproof_reference_data.sqlite"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT v FROM t").fetchall()
    finally:
        conn.close()
    assert rows == [("record-1",)]


def test_backup_without_reference_db_still_works(
        tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "REFERENCE_DB",
                        tmp_path / "none" / "fieldproof_reference_data.sqlite")
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects").mkdir()
    (tmp_path / "runs").mkdir()
    (tmp_path / "projects" / "e.txt").write_text("evidence")
    (tmp_path / "runs" / "r.txt").write_text("run")
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    assert not (snap / "reference_data").exists()
    problems, _ = verify_backup.verify(snap)
    assert problems == []


def test_backup_without_reference_db_fails_when_required(
        tmp_path, monkeypatch):
    """FIELDPROOF_REQUIRE_REFERENCE_DATA=1 must turn a missing reference
    DB into a hard backup failure, not a silently incomplete snapshot."""
    monkeypatch.setattr(config, "REQUIRE_REFERENCE_DATA", True)
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "REFERENCE_DB",
                        tmp_path / "none" / "fieldproof_reference_data.sqlite")
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects").mkdir()
    (tmp_path / "runs").mkdir()
    (tmp_path / "projects" / "e.txt").write_text("evidence")
    (tmp_path / "runs" / "r.txt").write_text("run")
    with pytest.raises(RuntimeError, match="reference database"):
        store.backup_all(tmp_path / "backups")


def test_verify_fails_when_reference_data_required_but_absent(
        tmp_path, monkeypatch):
    """A snapshot with no reference_data/ tree must fail verification
    when the deployment requires reference data."""
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "REFERENCE_DB",
                        tmp_path / "none" / "fieldproof_reference_data.sqlite")
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects").mkdir()
    (tmp_path / "runs").mkdir()
    (tmp_path / "projects" / "e.txt").write_text("evidence")
    (tmp_path / "runs" / "r.txt").write_text("run")
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    assert not (snap / "reference_data").exists()

    monkeypatch.setenv("FIELDPROOF_REQUIRE_REFERENCE_DATA", "1")
    problems, _ = verify_backup.verify(snap)
    assert any("reference_data" in p for p in problems)

    # Optional mode (local development) still accepts the same snapshot.
    monkeypatch.delenv("FIELDPROOF_REQUIRE_REFERENCE_DATA")
    problems, _ = verify_backup.verify(snap)
    assert problems == []


def test_verify_passes_with_reference_data_when_required(
        ref_pack, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDPROOF_REQUIRE_REFERENCE_DATA", "1")
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    problems, _ = verify_backup.verify(snap)
    assert problems == []


def test_restore_still_works_without_reference_data_when_optional(
        tmp_path, monkeypatch):
    """Optional local-dev backups restore cleanly with no reference pack."""
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "REFERENCE_DB",
                        tmp_path / "none" / "fieldproof_reference_data.sqlite")
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    (tmp_path / "projects").mkdir()
    (tmp_path / "runs").mkdir()
    (tmp_path / "projects" / "e.txt").write_text("evidence")
    (tmp_path / "runs" / "r.txt").write_text("run")
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    out = restore_mod.restore(snap, tmp_path / "restored")
    assert (tmp_path / "restored" / "projects" / "e.txt").is_file()
    assert "reference_data/" not in out["restored"]


def test_verify_flags_missing_reference_metadata(ref_pack, tmp_path):
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    (snap / "reference_data" / "sources.json").unlink()
    problems, _ = verify_backup.verify(snap)
    assert any("sources.json" in p for p in problems)


def test_verify_flags_corrupt_reference_db(ref_pack, tmp_path):
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    db = snap / "reference_data" / "fieldproof_reference_data.sqlite"
    db.write_bytes(b"not a sqlite database")
    problems, _ = verify_backup.verify(snap)
    assert any("reference_data" in p for p in problems)


def test_restore_restores_reference_data(ref_pack, tmp_path):
    result = store.backup_all(tmp_path / "backups")
    snap = Path(result["backup_dir"])
    target = tmp_path / "restored"
    out = restore_mod.restore(snap, target)
    assert "reference_data/" in out["restored"]
    restored_db = (target / "reference_data"
                   / "fieldproof_reference_data.sqlite")
    assert restored_db.is_file()
    conn = sqlite3.connect(f"file:{restored_db}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1
    finally:
        conn.close()
