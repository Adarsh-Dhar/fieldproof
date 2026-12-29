"""Tests for the external biodiversity reference-data integration.

Reference records are contextual lookups only — these tests verify query,
licensing, spatial and snapshot behaviour plus the API surface. They never
touch project survey evidence paths.
"""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store
from fieldproof.biodiversity import db as bio_db
from fieldproof.biodiversity import licensing, repository, service, spatial

ROOT = Path(__file__).resolve().parents[1]


def _load_pack_script(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "reference_data" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Keep the document store (links, run snapshots) out of the repo."""
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")


@pytest.fixture()
def ref_db(tmp_path, monkeypatch):
    """A tiny reference DB with two datasets and four records."""
    imp = _load_pack_script("import_into_sqlite")
    data_dir = tmp_path / "refdata"
    data_dir.mkdir()
    db_path = tmp_path / "ref.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(imp.DDL)
    now = "2026-01-01T00:00:00+00:00"
    for sid, title, lic in (
            ("nbn_atlas", "NBN Atlas", "CC BY 4.0"),
            ("ne_baps", "Natural England BAPS", "OGL v3.0")):
        conn.execute(
            "INSERT INTO external_reference_datasets (source_id,title,provider,"
            "organism_groups_json,data_kind,period,format,access_mode,licence,"
            "licence_url,attribution,landing_url,download_url,caveats_json,"
            "source_manifest_json,registered_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, title, "TestProvider", '["bat"]', "occurrence", "2020-2025",
             "csv", "public", lic, "", "TestProvider", "", "", "[]",
             json.dumps({"id": sid, "license": lic}), now))
    rows = [
        # record_id, source_id, sci, common, lat, lon, date, licence, preview
        ("nbn_atlas:1", "nbn_atlas", "Pipistrellus pipistrellus", "Common pipistrelle",
         52.0, -1.5, "2024-06-01", "CC BY 4.0", 0),
        ("nbn_atlas:2", "nbn_atlas", "Pipistrellus pipistrellus", "Common pipistrelle",
         52.5, -1.0, "2023-07-15", "CC BY 4.0", 0),
        ("nbn_atlas:3", "nbn_atlas", "Myotis daubentonii", "Daubenton's bat",
         52.01, -1.51, "2024-08-01", "", 1),
        ("ne_baps:9", "ne_baps", "Rhinolophus hipposideros", "Lesser horseshoe bat",
         53.0, -2.0, "2022-05-01", "OGL v3.0", 0),
    ]
    for rid, sid, sci, common, lat, lon, date, lic, prev in rows:
        conn.execute(
            "INSERT INTO external_reference_records (record_id,source_id,"
            "scientific_name,common_name,latitude,longitude,event_date,"
            "licence,not_project_survey_evidence,is_preview_record) "
            "VALUES (?,?,?,?,?,?,?,?,1,?)",
            (rid, sid, sci, common, lat, lon, date, lic, prev))
    conn.commit()
    conn.close()
    # A matching sources.json manifest: export licensing checks resolve
    # record source_ids against it, and unknown sources are blocked.
    (data_dir / "sources.json").write_text(json.dumps({"sources": [
        {"id": "nbn_atlas", "license": "CC BY 4.0"},
        {"id": "ne_baps", "license": "OGL v3.0"},
    ]}))
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", data_dir)
    monkeypatch.setattr(config, "REFERENCE_DB", db_path)
    return db_path


@pytest.fixture()
def client(monkeypatch, ref_db):
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


# ------------------------------------------------------------- unit tests --

def test_license_classification():
    assert licensing.classify("CC0 1.0") == "permissive"
    assert licensing.classify("CC BY 4.0") == "attribution_required"
    assert licensing.classify("OGL v3.0") == "attribution_required"
    assert licensing.classify("CC BY-NC 4.0") == "restricted"
    assert licensing.classify("") == "review_required"
    assert licensing.classify("some provider terms") == "review_required"


def test_spatial_helpers():
    # ~111 km per degree of latitude.
    d = spatial.haversine_km(52.0, -1.5, 53.0, -1.5)
    assert 110 < d < 112
    min_lat, max_lat, min_lon, max_lon = spatial.bounding_box(52.0, -1.5, 10)
    assert min_lat < 52.0 < max_lat and min_lon < -1.5 < max_lon
    assert max_lat - min_lat < 0.5  # 10 km is well under half a degree


def test_repository_status_and_datasets(ref_db):
    st = repository.status()
    assert st["available"] and st["datasets"] == 2 and st["records"] == 4
    ds = {d["source_id"]: d for d in repository.datasets()}
    assert ds["nbn_atlas"]["record_count"] == 3
    assert ds["ne_baps"]["licence_class"] == "attribution_required"


def test_repository_query_filters(ref_db):
    res = repository.query({"scientific_name": "Pipistrellus", "limit": 10})
    assert res["count"] == 2
    assert all(r["not_project_survey_evidence"] for r in res["records"])
    assert all(r["licence_class"] == "attribution_required"
               for r in res["records"])

    res = repository.query({"include_preview": False, "limit": 10})
    assert res["count"] == 3  # preview record excluded

    res = repository.query({"source_id": "ne_baps", "limit": 10})
    assert res["count"] == 1 and res["records"][0]["record_id"] == "ne_baps:9"


def test_repository_spatial_query(ref_db):
    # 52.0,-1.5 with 1 km radius catches only nbn_atlas:1 (~0 km) —
    # nbn_atlas:2 is ~60 km away, ne_baps:9 far further.
    res = repository.query({"lat": 52.0, "lon": -1.5, "radius_km": 1,
                            "limit": 10})
    ids = {r["record_id"] for r in res["records"]}
    assert "nbn_atlas:1" in ids and "nbn_atlas:2" not in ids
    near = next(r for r in res["records"] if r["record_id"] == "nbn_atlas:1")
    assert near["distance_km"] is not None and near["distance_km"] < 0.1

    res = repository.query({"lat": 52.0, "lon": -1.5, "radius_km": 100,
                            "limit": 10})
    ids = {r["record_id"] for r in res["records"]}
    assert "nbn_atlas:2" in ids and "ne_baps:9" not in ids


def test_repository_date_filter(ref_db):
    res = repository.query({"date_from": "2024-01-01", "date_to": "2024-12-31",
                            "limit": 10})
    dates = {r["event_date"] for r in res["records"]}
    assert dates == {"2024-06-01", "2024-08-01"}


def test_links_roundtrip(ref_db):
    link = repository.create_link(
        {"record_id": "nbn_atlas:1", "project": "site-a", "run_id": "run-1",
         "note": "context", "query_context": {"radius_km": 5}},
        created_by="tester")
    assert link["link_id"]
    links = repository.links(project="site-a")
    assert len(links) == 1 and links[0]["record_id"] == "nbn_atlas:1"
    assert repository.links(record_id="nope") == []


# ------------------------------------------------------------ service ------

def test_run_context_snapshot(ref_db):
    run = "testrun1"
    store.put(run, "meta", "project",
              {"folder": "site-a", "name": "Site A", "lat": 52.0, "lon": -1.5})
    store.put(run, "observation", "OBS-1",
              {"id": "OBS-1", "species": "Pipistrellus pipistrellus"})
    store.put(run, "observation", "OBS-2",
              {"id": "OBS-2", "species": "Myotis daubentonii"})
    snap = service.attach_run_context(run)
    assert snap["status"] == "captured"
    assert "nbn_atlas:1" in snap["external_context_ids"]
    assert snap["datasets_used"] == ["nbn_atlas"]
    assert snap["records_matched"] >= 1
    assert snap["db"]["sha256"]
    stored = store.get(run, "meta", "external_reference_context")
    assert stored["kind"] == "external_reference_context"


def test_run_context_unavailable_db(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REFERENCE_DB", tmp_path / "missing.db")
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "empty")
    # packaged fallback exists in repo — point PACKAGED at nothing
    monkeypatch.setattr(bio_db, "PACKAGED_PACK", tmp_path / "nopack")
    run = "testrun2"
    store.put(run, "meta", "project",
              {"folder": "site-b", "name": "Site B", "lat": 52.0, "lon": -1.5})
    snap = service.build_run_context(run)
    assert snap["status"] == "unavailable"
    assert snap["external_context_ids"] == []


def test_agent_query_scoped_to_project(ref_db):
    run = "testrun3"
    store.put(run, "meta", "project",
              {"folder": "site-c", "name": "Site C", "lat": 52.0, "lon": -1.5})
    out = service.query_for_agent(run, scientific_name="Pipistrellus")
    assert out["external_reference_context"] is True
    assert out["not_project_survey_evidence"] is True
    assert out["count"] == 1  # only the record within 5 km
    assert "never proof" in out["disclaimer"]


# ---------------------------------------------------------------- API ------

def test_api_endpoints(client):
    st = client.get("/biodiversity/status").json()
    assert st["available"] and st["datasets"] == 2

    ds = client.get("/biodiversity/datasets").json()["datasets"]
    assert {d["source_id"] for d in ds} == {"nbn_atlas", "ne_baps"}

    res = client.get("/biodiversity/records",
                     params={"scientific_name": "Pipistrellus"}).json()
    assert res["count"] == 2
    assert res["records"][0]["not_project_survey_evidence"] is True

    rec = client.get("/biodiversity/records/nbn_atlas:1").json()
    assert rec["record_id"] == "nbn_atlas:1"
    assert "raw_properties" in rec
    assert client.get("/biodiversity/records/nope").status_code == 404

    # spatial query
    res = client.get("/biodiversity/records",
                     params={"lat": 52.0, "lon": -1.5, "radius_km": 1}).json()
    assert any(r["record_id"] == "nbn_atlas:1" for r in res["records"])
    assert all("distance_km" in r for r in res["records"])

    # lat without lon rejected
    assert client.get("/biodiversity/records",
                      params={"lat": 52.0}).status_code == 422


def test_api_links_and_export(client):
    (config.PROJECTS / "site-a").mkdir(parents=True, exist_ok=True)
    r = client.post("/biodiversity/links", json={
        "record_id": "nbn_atlas:1", "project": "site-a", "note": "ctx"})
    assert r.status_code == 201
    links = client.get("/biodiversity/links",
                       params={"project": "site-a"}).json()["links"]
    assert len(links) == 1

    bad = client.post("/biodiversity/links", json={"record_id": "nope"})
    assert bad.status_code == 404

    csv_resp = client.get("/biodiversity/export.csv",
                          params={"scientific_name": "Pipistrellus"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    body = csv_resp.text
    assert "licence_class" in body and "nbn_atlas:1" in body


def test_api_nbn_disabled_by_default(client):
    r = client.post("/biodiversity/nbn/search",
                    json={"lat": 52.0, "lon": -1.5, "radius_km": 5})
    assert r.status_code == 403


def test_api_run_external_context(client, ref_db):
    run = "api-run-ctx"
    store.put(run, "meta", "project",
              {"folder": "site-d", "name": "Site D", "lat": 52.0, "lon": -1.5})
    store.put(run, "observation", "OBS-1",
              {"id": "OBS-1", "species": "Pipistrellus pipistrellus"})
    service.attach_run_context(run)
    r = client.get(f"/runs/{run}/external-context")
    assert r.status_code == 200
    assert r.json()["status"] == "captured"
    assert client.get("/runs/nonexistent-run/external-context").status_code in (404, 422)


def test_report_includes_external_context_section(ref_db):
    from fieldproof import report as report_mod
    run = "report-run"
    store.put(run, "meta", "project",
              {"folder": "site-e", "name": "Site E", "lat": 52.0, "lon": -1.5,
               "files": {}})
    store.put(run, "observation", "OBS-1",
              {"id": "OBS-1", "species": "Pipistrellus pipistrellus"})
    service.attach_run_context(run)
    data = report_mod.collect_report_data(run)
    assert data["external_context"]["status"] == "captured"
    md = report_mod.render_markdown(data)
    assert "External biodiversity reference context" in md
    assert "nbn_atlas" in md
