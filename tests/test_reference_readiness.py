"""FIELDPROOF_REQUIRE_REFERENCE_DATA readiness gate."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def _mkdb(datasets: int, records: int) -> None:
    path = config.reference_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE external_reference_datasets "
            "(source_id TEXT PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE external_reference_records "
            "(record_id TEXT PRIMARY KEY)")
        for i in range(datasets):
            conn.execute(
                "INSERT INTO external_reference_datasets VALUES (?)",
                (f"src-{i}",))
        for i in range(records):
            conn.execute(
                "INSERT INTO external_reference_records VALUES (?)",
                (f"rec-{i}",))
        conn.commit()
    finally:
        conn.close()


def test_missing_reference_db_fails_readiness(client, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_REFERENCE_DATA", True)
    r = client.get("/readyz")
    assert r.status_code == 503
    check = r.json()["checks"]["reference_data"]
    assert check["ok"] is False
    assert "missing" in check["detail"].lower()


def test_empty_reference_db_fails_readiness(client, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_REFERENCE_DATA", True)
    _mkdb(datasets=0, records=0)
    r = client.get("/readyz")
    assert r.status_code == 503
    check = r.json()["checks"]["reference_data"]
    assert check["ok"] is False
    assert "empty" in check["detail"].lower()


def test_populated_reference_db_passes_readiness(client, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_REFERENCE_DATA", True)
    _mkdb(datasets=2, records=5)
    r = client.get("/readyz")
    assert r.status_code == 200
    check = r.json()["checks"]["reference_data"]
    assert check["ok"] is True
    assert check["detail"]["records"] == 5
    assert check["detail"]["datasets"] == 2
    assert check["detail"]["status"] == "available"


def test_reference_check_skipped_when_flag_off(client, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_REFERENCE_DATA", False)
    r = client.get("/readyz")
    assert r.status_code == 200
    assert "reference_data" not in r.json()["checks"]
