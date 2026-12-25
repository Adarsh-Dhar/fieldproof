"""Tests for immutable per-run evidence snapshots and the
GET /runs/{run_id}/evidence.zip download endpoint."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, config, ingest, store

ORIG_ROOT = make_demo.ROOT


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("zipenv")
    old_projects, old_output = config.PROJECTS, config.OUTPUT
    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    make_demo.ROOT = tmp / "projects"
    make_demo.make("flawed", True)
    yield tmp
    config.PROJECTS, config.OUTPUT = old_projects, old_output
    make_demo.ROOT = ORIG_ROOT


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def test_snapshot_created_at_ingest(env):
    ingest.ingest("zip-run-1", "flawed")
    snap_dir = config.OUTPUT / "evidence_snapshots" / "zip-run-1"
    assert snap_dir.is_dir()
    for name in ("project.json", "observations.csv", "surveys.csv",
                 "report.md"):
        assert (snap_dir / name).is_file(), name
    manifest = json.loads(
        (snap_dir / "FIELDPROOF_EVIDENCE_MANIFEST.json").read_text())
    assert manifest["run_id"] == "zip-run-1"
    assert manifest["manifest_sha256"]
    paths = {f["path"] for f in manifest["files"]}
    assert "observations.csv" in paths
    meta = store.get("zip-run-1", "meta", "evidence_snapshot")
    assert meta["relative_dir"] == "evidence_snapshots/zip-run-1"
    assert meta["manifest_sha256"] == manifest["manifest_sha256"]


def test_zip_contains_pre_audit_evidence(client, env):
    project_dir = config.PROJECTS / "flawed"
    original_obs = (project_dir / "observations.csv").read_bytes()
    ingest.ingest("zip-run-2", "flawed")
    # Mutate the LIVE project after the audit — the archive must not see it.
    (project_dir / "observations.csv").write_bytes(
        b"id,survey_id,species,datetime,lat,lon\nTAMPERED\n")
    try:
        r = client.get("/runs/zip-run-2/evidence.zip")
        assert r.status_code == 200, r.text
        assert "zip" in r.headers["content-type"]
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        names = set(zf.namelist())
        assert "observations.csv" in names
        assert "FIELDPROOF_EVIDENCE_MANIFEST.json" in names
        assert zf.read("observations.csv") == original_obs
        man = json.loads(zf.read("FIELDPROOF_EVIDENCE_MANIFEST.json"))
        assert man["run_id"] == "zip-run-2"
        entries = {f["path"]: f for f in man["files"]}
        for rel, f in entries.items():
            data = zf.read(rel)
            assert hashlib.sha256(data).hexdigest() == f["sha256"]
            assert len(data) == f["bytes"]
        # The tampered live file content must not appear anywhere.
        assert b"TAMPERED" not in zf.read("observations.csv")
    finally:
        (project_dir / "observations.csv").write_bytes(original_obs)


def test_zip_unknown_or_unsnapshotted_run(client):
    store.put("zip-ghost", "meta", "project", {"folder": "flawed"})
    assert client.get("/runs/zip-ghost/evidence.zip").status_code == 404
    assert client.get("/runs/zip-nope/evidence.zip").status_code == 404


def test_zip_detects_snapshot_corruption(client, env):
    ingest.ingest("zip-run-3", "flawed")
    victim = config.OUTPUT / "evidence_snapshots" / "zip-run-3" \
        / "surveys.csv"
    victim.write_bytes(b"corrupted")
    r = client.get("/runs/zip-run-3/evidence.zip")
    assert r.status_code == 409


def test_zip_missing_snapshot_file(client, env):
    ingest.ingest("zip-run-4", "flawed")
    victim = config.OUTPUT / "evidence_snapshots" / "zip-run-4" \
        / "observations.csv"
    victim.unlink()
    r = client.get("/runs/zip-run-4/evidence.zip")
    assert r.status_code == 409


def test_snapshot_rejects_unsafe_manifest_paths(tmp_path):
    """A crafted manifest path can never escape the project folder."""
    project = tmp_path / "proj"
    project.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    import fieldproof.config as cfg
    old_out = cfg.OUTPUT
    cfg.OUTPUT = out
    try:
        with pytest.raises(ValueError):
            ingest._snapshot_evidence(
                "snap-evil", project,
                {"../escape.txt": {"sha256": "0" * 64}}, "m" * 64)
        with pytest.raises(ValueError):
            ingest._snapshot_evidence(
                "snap-evil2", project,
                {"/abs/path.txt": {"sha256": "0" * 64}}, "m" * 64)
        assert not (out / "evidence_snapshots").exists() or \
            not list((out / "evidence_snapshots").rglob("escape.txt"))
    finally:
        cfg.OUTPUT = old_out


def test_snapshot_hash_mismatch_aborts(env, tmp_path):
    """If a copied file does not match the manifest digest, the partial
    snapshot is removed and ingestion fails."""
    project = tmp_path / "proj2"
    project.mkdir()
    (project / "a.csv").write_text("x\n")
    real_sha = hashlib.sha256(b"x\n").hexdigest()
    files = {"a.csv": {"sha256": "0" * 64}}
    out = tmp_path / "out2"
    out.mkdir()
    import fieldproof.config as cfg
    old_out = cfg.OUTPUT
    cfg.OUTPUT = out
    try:
        with pytest.raises(ValueError):
            ingest._snapshot_evidence("snap-bad", project, files, "m" * 64)
        # Nothing usable was left behind.
        leftovers = list((out / "evidence_snapshots").glob(".snap-*")) \
            if (out / "evidence_snapshots").exists() else []
        assert leftovers == []
        assert not (out / "evidence_snapshots" / "snap-bad").exists()
    finally:
        cfg.OUTPUT = old_out
