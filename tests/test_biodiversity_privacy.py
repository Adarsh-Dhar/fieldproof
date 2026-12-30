"""Privacy tests for the biodiversity reference-data API.

Reference records carry third-party ecological coordinates. Callers
without ``evidence.precise_locations`` must receive sanitised records on
every endpoint — list, detail, live NBN search, CSV export and stored
link context — and permitted precise access must be audit-logged.
"""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store
from fieldproof.auth import sessions as auth_sessions
from fieldproof.auth import users as auth_users

ROOT = Path(__file__).resolve().parents[1]
API_KEY = "k" * 40


def _load_pack_script(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "reference_data" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "refdata")
    (tmp_path / "refdata").mkdir(exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", API_KEY)


@pytest.fixture()
def ref_db(tmp_path, monkeypatch):
    """Tiny reference DB; records carry coordinates, raw properties and
    GeoJSON geometry that must not leak to unauthorised callers."""
    imp = _load_pack_script("import_into_sqlite")
    data_dir = tmp_path / "refdata"
    db_path = tmp_path / "ref.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(imp.DDL)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute(
        "INSERT INTO external_reference_datasets (source_id,title,provider,"
        "organism_groups_json,data_kind,period,format,access_mode,licence,"
        "licence_url,attribution,landing_url,download_url,caveats_json,"
        "source_manifest_json,registered_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("nbn_atlas", "NBN Atlas", "TestProvider", '["bat"]', "occurrence",
         "2020-2025", "csv", "public", "CC BY 4.0", "", "TestProvider",
         "", "", "[]", json.dumps({"id": "nbn_atlas",
                                   "license": "CC BY 4.0"}), now))
    conn.execute(
        "INSERT INTO external_reference_records (record_id,source_id,"
        "scientific_name,common_name,latitude,longitude,event_date,"
        "licence,raw_properties_json,geometry_json,"
        "not_project_survey_evidence,is_preview_record) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,1,0)",
        ("nbn_atlas:1", "nbn_atlas", "Pipistrellus pipistrellus",
         "Common pipistrelle", 52.123456, -1.123456, "2024-06-01",
         "CC BY 4.0",
         json.dumps({"decimalLatitude": 52.123456,
                     "decimalLongitude": -1.123456,
                     "verbatimCoordinates": "at the badger sett"}),
         json.dumps({"type": "Point",
                     "coordinates": [-1.123456, 52.123456]})))
    conn.commit()
    conn.close()
    (data_dir / "sources.json").write_text(json.dumps({"sources": [
        {"id": "nbn_atlas", "license": "CC BY 4.0"}]}))
    monkeypatch.setattr(config, "REFERENCE_DB", db_path)
    return db_path


def _mkuser(email, role, credentials="unverified"):
    user = auth_users.create_user(
        full_name=email.split("@")[0], email=email,
        password="correct-horse-1234", role=role)
    if credentials != "unverified":
        auth_users.set_credentials_status(
            user["user_id"], credentials, verified_by="admin")
    return user


def _token(user):
    return auth_sessions.create_session(user)["token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def actors():
    admin = _mkuser("admin@x.com", "administrator", "verified")
    pm = _mkuser("pm@x.com", "project_manager")
    eco = _mkuser("eco@x.com", "ecologist_reviewer", "verified")
    ro = _mkuser("ro@x.com", "read_only_auditor")
    return {"admin": _token(admin), "pm": _token(pm),
            "eco": _token(eco), "ro": _token(ro)}


def _client():
    return TestClient(api.app)


def _access_events():
    return list(store.all_("biodiversity", "access_event").values())


def test_read_only_auditor_gets_no_coordinates(ref_db, actors):
    c = _client()
    res = c.get("/biodiversity/records",
                params={"scientific_name": "Pipistrellus"},
                headers=_h(actors["ro"])).json()
    rec = res["records"][0]
    for key in ("latitude", "longitude", "geometry_json", "coordinates"):
        assert key not in rec or rec[key] is None
    assert rec["location_redacted"] is True
    assert rec["scientific_name"] == "Pipistrellus pipistrellus"

    detail = c.get("/biodiversity/records/nbn_atlas:1",
                   headers=_h(actors["ro"])).json()
    assert "raw_properties" not in detail
    assert "latitude" not in detail and "longitude" not in detail


def test_read_only_auditor_export_has_no_precise_columns(ref_db, actors):
    c = _client()
    # read_only_auditor lacks biodiversity.export; the project manager can
    # export but still lacks evidence.precise_locations.
    resp = c.get("/biodiversity/export.csv",
                 params={"scientific_name": "Pipistrellus"},
                 headers=_h(actors["pm"]))
    assert resp.status_code == 200
    header = resp.text.splitlines()[0]
    for col in ("latitude", "longitude", "grid_reference", "geometry"):
        assert col not in header
    assert "52.123456" not in resp.text
    assert "-1.123456" not in resp.text


def test_verified_ecologist_keeps_precise_and_is_logged(ref_db, actors):
    c = _client()
    res = c.get("/biodiversity/records/nbn_atlas:1",
                headers=_h(actors["eco"])).json()
    assert res["latitude"] == 52.123456
    assert res["raw_properties"]["decimalLatitude"] == 52.123456
    events = [e for e in _access_events()
              if e.get("event") == "biodiversity_precise_access"]
    assert events and events[-1]["record_id"] == "nbn_atlas:1"
    assert events[-1]["actor_role"] == "ecologist_reviewer"


def test_link_query_context_cannot_leak_locations(ref_db, actors):
    c = _client()
    r = c.post("/biodiversity/links", headers=_h(actors["admin"]),
               json={"record_id": "nbn_atlas:1",
                     "query_context": {"lat": 52.123456, "lon": -1.123456,
                                       "radius_km": 5, "note": "ok"}})
    assert r.status_code == 201
    links = c.get("/biodiversity/links",
                  headers=_h(actors["ro"])).json()["links"]
    ctx = links[0]["query_context"]
    assert "lat" not in ctx and "lon" not in ctx
    assert ctx.get("radius_km") == 5
    # privileged caller still sees the stored context
    links_admin = c.get("/biodiversity/links",
                        headers=_h(actors["admin"])).json()["links"]
    assert links_admin[0]["query_context"]["lat"] == 52.123456


def test_geojson_geometry_cannot_bypass_sanitization(ref_db, actors):
    c = _client()
    res = c.get("/biodiversity/records",
                params={"scientific_name": "Pipistrellus"},
                headers=_h(actors["ro"])).json()
    rec = res["records"][0]
    assert "geometry_json" not in rec
    assert "coordinates" not in json.dumps(rec)


def test_permission_decision_workflow_is_admin_only(ref_db, actors):
    c = _client()
    body = {"source_id": "nbn_atlas", "record_id": "nbn_atlas:1",
            "decision": "grant", "scope": "commercial_use",
            "licence": "CC BY 4.0",
            "reference": "provider-ticket-1", "evidence": "email"}
    for who in ("pm", "eco", "ro"):
        r = c.post("/biodiversity/permission-decisions",
                   json=body, headers=_h(actors[who]))
        assert r.status_code == 403, (who, r.status_code, r.text)
    r = c.post("/biodiversity/permission-decisions", json=body,
               headers={"X-API-Key": API_KEY})
    assert r.status_code == 403

    r = c.post("/biodiversity/permission-decisions", json=body,
               headers=_h(actors["admin"]))
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["decision"] == "grant"
    assert saved["decided_by"] != "admin"  # identity comes from session
    assert saved["reference"] == "provider-ticket-1"

    listed = c.get("/biodiversity/permission-decisions",
                   params={"source_id": "nbn_atlas"},
                   headers=_h(actors["admin"])).json()["decisions"]
    assert listed[-1]["record_id"] == "nbn_atlas:1"
    assert c.get("/biodiversity/permission-decisions",
                 headers=_h(actors["ro"])).status_code == 403

    r = c.post("/biodiversity/permission-decisions",
               json=body | {"decision": "deny"},
               headers=_h(actors["admin"]))
    assert r.status_code == 201
    listed = c.get("/biodiversity/permission-decisions",
                   params={"source_id": "nbn_atlas"},
                   headers=_h(actors["admin"])).json()["decisions"]
    assert listed[-1]["decision"] == "deny"


def test_nbn_live_search_is_sanitized(ref_db, actors, monkeypatch):
    import fieldproof.biodiversity.nbn_client as nbn
    monkeypatch.setattr(config, "NBN_ENABLED", True)
    monkeypatch.setattr(nbn, "_fetch_page", lambda params, timeout: {
        "totalRecords": 1,
        "occurrences": [{
            "uuid": "u1", "decimalLatitude": 52.5, "decimalLongitude": -1.5,
            "scientificName": "Pipistrellus pipistrellus",
            "license": "CC BY 4.0"}]})
    c = _client()
    resp = c.post("/biodiversity/nbn/search",
                  json={"lat": 52.0, "lon": -1.5, "radius_km": 5},
                  headers=_h(actors["ro"]))
    assert resp.status_code == 200
    rec = resp.json()["records"][0]
    assert "latitude" not in rec and "longitude" not in rec
    assert rec["location_redacted"] is True
