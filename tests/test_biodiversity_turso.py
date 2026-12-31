"""Tests for the remote Turso/libsql biodiversity reference provider."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from fieldproof import config, store
from fieldproof.biodiversity import db as bio_db
from fieldproof.biodiversity import repository, service

ROOT = Path(__file__).resolve().parents[1]


def _load_pack_script(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "reference_data" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FTS_DDL = """
CREATE VIRTUAL TABLE extref_text_fts USING fts5(
  scientific_name, common_name, taxon_group, source_provider,
  content='external_reference_records', content_rowid='rowid',
  tokenize='trigram')
"""


def _seeded_sqlite(with_fts=False):
    """A sqlite3 connection with the reference schema and test rows."""
    imp = _load_pack_script("import_into_sqlite")
    conn = sqlite3.connect(":memory:")
    conn.executescript(imp.DDL)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute(
        "INSERT INTO external_reference_datasets (source_id,title,provider,"
        "organism_groups_json,data_kind,period,format,access_mode,licence,"
        "licence_url,attribution,landing_url,download_url,caveats_json,"
        "source_manifest_json,registered_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("nbn_atlas", "NBN Atlas", "TestProvider", '["bat"]', "occurrence",
         "2020-2025", "csv", "public", "CC BY 4.0", "", "TestProvider", "",
         "", "[]", json.dumps({"id": "nbn_atlas", "license": "CC BY 4.0"}),
         now))
    rows = [
        ("nbn_atlas:1", "nbn_atlas", "Pipistrellus pipistrellus",
         "Common pipistrelle", 52.0, -1.5, "2024-06-01", "CC BY 4.0", 0),
        ("nbn_atlas:2", "nbn_atlas", "Pipistrellus pipistrellus",
         "Common pipistrelle", 52.5, -1.0, "2023-07-15", "CC BY 4.0", 0),
        ("nbn_atlas:preview", "nbn_atlas", "Myotis daubentonii",
         "Daubenton's bat", 52.01, -1.51, "2024-08-01", "", 1),
    ]
    for rid, sid, sci, common, lat, lon, date, lic, prev in rows:
        conn.execute(
            "INSERT INTO external_reference_records (record_id,source_id,"
            "scientific_name,common_name,latitude,longitude,event_date,"
            "licence,not_project_survey_evidence,is_preview_record,"
            "raw_properties_json) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
            (rid, sid, sci, common, lat, lon, date, lic, prev,
             json.dumps({"occurrenceID": rid})))
    if with_fts:
        conn.execute(FTS_DDL)
        conn.execute(
            "INSERT INTO extref_text_fts(extref_text_fts) "
            "VALUES('rebuild')")
    conn.commit()
    return conn


def _remote_connection(with_fts=False):
    """A sqlite3-backed stand-in for libsql's tuple-row remote cursor."""
    return bio_db._RemoteConnection(_seeded_sqlite(with_fts=with_fts))


@pytest.fixture()
def turso(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(bio_db, "_connect_turso", _remote_connection)
    return _remote_connection


def test_turso_status_and_datasets(turso):
    st = repository.status()
    assert st["available"] is True
    assert st["provider"] == "turso"
    assert st["remote"] is True
    assert st["packaged_fallback"] is False
    assert st["db_path"] == "libsql://fieldproof-test.turso.io"
    assert st["datasets"] == 1
    assert st["records"] == 3
    assert st["preview_records"] == 1

    datasets = repository.datasets()
    assert len(datasets) == 1
    assert datasets[0]["source_id"] == "nbn_atlas"
    assert datasets[0]["record_count"] == 3
    assert datasets[0]["preview_records"] == 1


def test_turso_dataset_counts_table_is_used(monkeypatch):
    conn = _seeded_sqlite()
    conn.execute(
        "INSERT OR REPLACE INTO external_reference_dataset_counts "
        "(source_id, record_count, preview_records) VALUES ('nbn_atlas', 999, 7)")
    conn.commit()
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(
        bio_db, "_connect_turso",
        lambda: bio_db._RemoteConnection(conn))
    ds = repository.datasets()
    assert ds[0]["record_count"] == 999
    assert ds[0]["preview_records"] == 7


def test_turso_status_uses_dataset_counts_table(monkeypatch):
    conn = _seeded_sqlite()
    conn.execute(
        "INSERT OR REPLACE INTO external_reference_dataset_counts "
        "(source_id, record_count, preview_records) VALUES ('nbn_atlas', 999, 7)")
    conn.commit()
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(
        bio_db, "_connect_turso",
        lambda: bio_db._RemoteConnection(conn))
    st = repository.status()
    assert st["available"] is True
    assert st["records"] == 999
    assert st["preview_records"] == 7


def test_turso_query_maps_rows_and_filters(turso):
    result = repository.query({
        "scientific_name": "Pipistrellus",
        "include_preview": False,
        "limit": 10,
    })
    assert result["total"] == 2
    assert result["count"] == 2
    assert all(r["not_project_survey_evidence"] for r in result["records"])
    assert all(r["licence_class"] == "attribution_required"
               for r in result["records"])

    page = repository.query({
        "scientific_name": "Pipistrellus",
        "include_preview": False,
        "limit": 1,
        "offset": 1,
    })
    assert page["count"] == 1
    assert page["records"][0]["record_id"] == "nbn_atlas:1"


def test_turso_query_uses_fts_index_when_present(monkeypatch):
    """With extref_text_fts built, text filters return LIKE-equivalent
    results through the trigram index."""
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(
        bio_db, "_connect_turso",
        lambda: _remote_connection(with_fts=True))

    result = repository.query({
        "scientific_name": "Pipistrellus",
        "include_preview": False,
        "limit": 10,
    })
    assert result["total"] == 2
    assert result["count"] == 2
    assert {r["record_id"] for r in result["records"]} == {
        "nbn_atlas:1", "nbn_atlas:2"}

    # Common-name substring also resolves through the index.
    common = repository.query({
        "scientific_name": "pipistrelle",
        "include_preview": False,
        "limit": 10,
    })
    assert common["total"] == 2

    # Terms under 3 chars fall back to LIKE and still match.
    short = repository.query({
        "scientific_name": "Myotis daubentonii"[:2],
        "include_preview": True,
        "limit": 10,
    })
    assert short["total"] == 1


def test_turso_get_and_raw_properties(turso):
    rec = repository.get("nbn_atlas:preview")
    assert rec["scientific_name"] == "Myotis daubentonii"
    assert rec["is_preview_record"] is True
    assert repository.raw_properties("nbn_atlas:preview") == {
        "occurrenceID": "nbn_atlas:preview"}


def test_turso_exact_scientific_name_filter(turso):
    exact = repository.query({
        "scientific_name": "Pipistrellus", "scientific_name_exact": True,
        "limit": 10,
    })
    assert exact["total"] == 0
    substring = repository.query({
        "scientific_name": "Pipistrellus", "limit": 10,
    })
    assert substring["total"] == 2


def test_turso_spatial_query_uses_python_postfilter(turso):
    result = repository.query({
        "lat": 52.0, "lon": -1.5, "radius_km": 1,
        "include_preview": False, "limit": 10,
    })
    assert result["count"] == 1
    assert result["records"][0]["record_id"] == "nbn_atlas:1"
    assert result["records"][0]["distance_km"] == pytest.approx(0.0, abs=0.01)


def test_turso_unavailable_never_falls_back_to_preview(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "bad-token")

    def fail():
        raise RuntimeError("remote auth failed")

    monkeypatch.setattr(bio_db, "_connect_turso", fail)
    st = repository.status()
    assert st["available"] is False
    assert st["provider"] == "turso"
    assert "remote auth failed" in st["message"]
    assert st["records"] == 0
    with pytest.raises(FileNotFoundError):
        service.datasets()


def test_turso_missing_token_is_unavailable(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE_DB_MODE", "turso")
    monkeypatch.setattr(config, "TURSO_DATABASE_URL",
                        "libsql://fieldproof-test.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "")
    assert bio_db.db_ready() is False
    st = repository.status()
    assert st["available"] is False
    assert "TURSO_AUTH_TOKEN" in st["message"]


def test_turso_rejects_write_connections(turso):
    with pytest.raises(PermissionError):
        bio_db.connect(readonly=False)


def test_turso_run_fingerprint_is_remote_not_file_hash(turso):
    fp = service._db_fingerprint()
    assert fp["provider"] == "turso"
    assert fp["remote"] is True
    assert fp["db_path"] == "libsql://fieldproof-test.turso.io"
    assert fp["sha256"] == ""


def test_turso_backup_records_provider_without_copying_db(tmp_path, turso):
    target = tmp_path / "backup"
    written = store.backup_reference_data(target)
    root = target / "reference_data"
    assert not (root / "fieldproof_reference_data.sqlite").exists()
    manifest = json.loads(
        (root / "reference_data_backup_manifest.json").read_text())
    assert manifest["provider"] == "turso"
    assert manifest["reference_db"] == "libsql://fieldproof-test.turso.io"
    assert str(root / "reference_data_backup_manifest.json") in written
