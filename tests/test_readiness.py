"""Tests for the pre-audit evidence readiness inspection.

Readiness is read-only: it must never create audit runs, write store
records or call a model. Blockers are technical only — ecological defects
(warnings) must never stop an audit.
"""
import io
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, readiness, store

PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

META = {"name": "test", "lat": 52.0, "lon": -1.5,
        "jurisdiction": "England", "survey_type": "NBW",
        "timezone": "Europe/London", "as_of": "2026-12-21",
        "required_seasons": [], "data_classification": "synthetic"}

SURVEYS = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor,"
           "weather_start_temp_c,weather_start_wind_ms,weather_start_rain_mm,"
           "weather_end_temp_c,weather_end_wind_ms,weather_end_rain_mm,"
           "weather_notes\n"
           "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist,"
           "12,2,0,11,2,0,dry\n")

OBS = ("id,survey_id,species,datetime,lat,lon,uncertainty_m\n"
       "OBS-1,SV-1,Pipistrellus pygmaeus,2026-06-24T23:00,"
       "52.001,-1.499,10\n")

FC_POLY = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {},
     "geometry": {"type": "Polygon", "coordinates": [
         [[-1.5, 52.0], [-1.497, 52.0], [-1.497, 52.003],
          [-1.5, 52.003], [-1.5, 52.0]]]}}]}
FC_LINE = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {},
     "geometry": {"type": "LineString",
                  "coordinates": [[-1.4995, 52.0], [-1.4995, 52.003]]}}]}


def make_project(root: Path, name="p", meta=None, report="# Report\n\nText.\n",
                 surveys=SURVEYS, obs=OBS, files=None, skip=(), photos=True):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(json.dumps(meta or META))
    if report is not None:
        (d / "report.md").write_text(report)
    if surveys is not None:
        (d / "surveys.csv").write_text(surveys)
    if obs is not None:
        (d / "observations.csv").write_text(obs)
    for fname, payload in {
        "boundary.geojson": FC_POLY, "planned_route.geojson": FC_LINE,
        "survey_tracks.geojson": FC_LINE, "habitats.geojson": FC_POLY,
    }.items():
        (d / fname).write_text(json.dumps(payload))
    for fname, content in (files or {}).items():
        (d / fname).parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, (dict, list)):
            (d / fname).write_text(json.dumps(content))
        elif isinstance(content, str):
            (d / fname).write_text(content)
        else:
            (d / fname).write_bytes(content)
    if photos:
        # a real PNG so the photographs check passes when wanted
        (d / "photos").mkdir(exist_ok=True)
        (d / "photos" / "p1.png").write_bytes(PNG)
    for fname in skip:
        (d / fname).unlink(missing_ok=True)
    return d


@pytest.fixture()
def projects(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    return config.PROJECTS


def check(result, cid):
    return next(c for c in result["checks"] if c["id"] == cid)


def test_clean_project_is_ready(projects):
    make_project(projects)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready", [c for c in r["checks"]
                                    if c["status"] != "passed"]
    assert r["summary"] == {"passed": r["summary"]["passed"],
                            "warnings": 0, "blockers": 0}
    assert len(r["manifest_sha256"]) == 64
    assert r["files"] and all(f["sha256"] for f in r["files"])


def test_flawed_project_warns_but_stays_auditable(projects):
    obs = OBS + "OBS-2,SV-99,Plecotus auritus,2026-06-24T23:10," \
                "52.001,-1.498,10\n"
    make_project(projects, obs=obs)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    ref = check(r, "survey_references")
    assert ref["status"] == "warning" and "SV-99" in ref["message"]
    assert ref["file"] == "observations.csv"


def test_missing_observations_blocks(projects):
    make_project(projects, obs=None)
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    c = check(r, "observations_csv")
    assert c["status"] == "blocker"
    assert "observations.csv is missing" in c["message"]


def test_missing_surveys_blocks(projects):
    make_project(projects, surveys=None)
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    assert "surveys.csv is missing" in check(r, "surveys_csv")["message"]


def test_missing_report_blocks(projects):
    make_project(projects, report=None)
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    assert check(r, "survey_report")["status"] == "blocker"


def test_ambiguous_reports_block(projects):
    make_project(projects, report=None,
                 files={"report_a.md": "# A\n", "report_b.md": "# B\n"})
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    assert "Ambiguous" in check(r, "survey_report")["message"]


def test_invalid_project_json_blocks(projects):
    make_project(projects)
    (projects / "p" / "project.json").write_text("{not json")
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    assert check(r, "project_metadata")["status"] == "blocker"


def test_invalid_timezone_blocks(projects):
    make_project(projects, meta={**META, "timezone": "Mars/Olympus_Mons"})
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    assert check(r, "project_scope")["status"] == "blocker"


def test_bad_csv_schema_blocks_with_missing_columns(projects):
    make_project(projects, surveys="survey_id,day\nSV-1,2026-12-12\n")
    r = readiness.inspect_project("p")
    assert r["status"] == "blocked"
    msg = check(r, "surveys_csv")["message"]
    assert "survey_date" in msg and "missing columns" in msg


def test_malformed_geojson_is_warning_not_blocker(projects):
    make_project(projects,
                 files={"boundary.geojson": "{not valid json"})
    # overwrite the good boundary written by the helper
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    assert check(r, "geo_boundary")["status"] == "warning"


def test_inline_weather_complete_start_and_end(projects):
    make_project(projects)  # helper surveys.csv has both phases filled
    r = readiness.inspect_project("p")
    assert check(r, "weather_records")["status"] == "passed"


def test_inline_weather_start_only_warns(projects):
    surveys = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor,"
               "weather_start_temp_c,weather_start_wind_ms\n"
               "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist,12,2\n")
    make_project(projects, surveys=surveys)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    c = check(r, "weather_records")
    assert c["status"] == "warning" and "end" in c["message"]


def test_inline_weather_end_only_warns(projects):
    surveys = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor,"
               "weather_end_temp_c,weather_end_rain_mm\n"
               "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist,11,0\n")
    make_project(projects, surveys=surveys)
    r = readiness.inspect_project("p")
    assert check(r, "weather_records")["status"] == "warning"
    assert "start" in check(r, "weather_records")["message"]


def test_inline_weather_qualitative_values_count(projects):
    # Beaufort force and a rain description are qualitative weather
    # evidence — they document the endpoint without being numbers.
    surveys = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor,"
               "weather_start_wind_beaufort,weather_start_rain_desc,"
               "weather_end_wind_desc,weather_end_rain_desc\n"
               "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist,"
               "3,none,light wind,none\n")
    make_project(projects, surveys=surveys)
    r = readiness.inspect_project("p")
    assert check(r, "weather_records")["status"] == "passed"


def test_inline_weather_single_field_warns(projects):
    # The reviewer's example: one numeric field is not endpoint coverage.
    surveys = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor,"
               "weather_start_temp_c\n"
               "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist,6\n")
    make_project(projects, surveys=surveys)
    r = readiness.inspect_project("p")
    assert check(r, "weather_records")["status"] == "warning"


def test_missing_weather_endpoint_warns(projects):
    # Survey has no inline weather; the weather CSV covers only one
    # endpoint, so the missing phase must surface as a warning.
    surveys = ("id,survey_date,walk_start,walk_end,method,equipment,surveyor\n"
               "SV-1,2026-06-24,22:00,23:30,nbw,detector,ecologist\n")
    weather = ("survey_id,recorded_at,temperature_c\n"
               "SV-1,2026-06-24T22:00,12\n")
    make_project(projects, surveys=surveys,
                 files={"weather.csv": weather})
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    assert check(r, "weather_records")["status"] == "warning"


def test_missing_coordinate_precision_warns(projects):
    obs = ("id,survey_id,species,datetime,lat,lon\n"
           "OBS-1,SV-1,Pipistrellus pygmaeus,2026-06-24T23:00,"
           "52.001,-1.499\n")
    make_project(projects, obs=obs)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    assert check(r, "coordinate_completeness")["status"] == "warning"


def test_missing_photographs_is_informational(projects):
    make_project(projects, photos=False)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready"
    assert check(r, "photographs")["status"] == "passed"


def test_manifest_hash_changes_when_file_changes(projects):
    make_project(projects)
    r1 = readiness.inspect_project("p")
    (projects / "p" / "report.md").write_text("# Changed\n")
    r2 = readiness.inspect_project("p")
    assert r1["manifest_sha256"] != r2["manifest_sha256"]


def test_empty_project_is_blocked(projects):
    (projects / "empty").mkdir()
    r = readiness.inspect_project("empty")
    assert r["status"] == "blocked"
    assert r["summary"]["blockers"] > 0


def test_readiness_creates_no_audit(projects):
    make_project(projects)
    before = set(store.jobs())
    readiness.inspect_project("p")
    readiness.inspect_project("p")
    assert set(store.jobs()) == before


# ------------------------------------------------------------- http api ----

@pytest.fixture()
def client(projects, monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def test_readiness_endpoint(client):
    make_project(config.PROJECTS)
    r = client.get("/projects/p/readiness")
    assert r.status_code == 200
    body = r.json()
    for key in ("project", "status", "checked_at", "manifest_sha256",
                    "summary", "checks", "files"):
        assert key in body
    assert body["status"] in ("ready", "ready_with_warnings", "blocked")
    assert client.get("/projects/nope/readiness").status_code == 404


def test_blocked_start_run_returns_409_and_no_job(projects, client):
    make_project(projects, obs=None)
    r = client.post("/projects/p/runs", params={"offline": True})
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "READINESS_BLOCKED"
    assert detail["readiness"]["status"] == "blocked"
    assert not api._JOBS


def test_ready_project_starts_without_acknowledgement(projects, client):
    make_project(projects, name="ready-p")
    r = client.post("/projects/ready-p/runs", params={"offline": True})
    assert r.status_code == 200, r.text
    assert r.json()["run_id"]


def test_warning_project_requires_manifest_ack(projects, client):
    obs = OBS + ("OBS-2,SV-99,Plecotus auritus,"
                 "2026-06-24T23:10,52.001,-1.498,10\n")
    make_project(projects, name="warned-p", obs=obs)
    readiness = client.get("/projects/warned-p/readiness").json()
    digest = readiness["manifest_sha256"]
    # No acknowledgement.
    r = client.post("/projects/warned-p/runs", params={"offline": True})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "READINESS_ACK_REQUIRED"
    # Exact hash acknowledgement.
    r = client.post(
        "/projects/warned-p/runs",
        params={"offline": True,
                "acknowledged_manifest_sha256": digest},
    )
    assert r.status_code == 200


def test_stale_manifest_ack_is_rejected(projects, client):
    obs = OBS + ("OBS-2,SV-99,Plecotus auritus,"
                 "2026-06-24T23:10,52.001,-1.498,10\n")
    d = make_project(projects, name="stale-p", obs=obs)
    old_hash = client.get(
        "/projects/stale-p/readiness").json()["manifest_sha256"]
    # Change the evidence after acknowledgement.
    with (d / "observations.csv").open("a") as f:
        f.write("OBS-3,SV-1,Pipistrellus pipistrellus,"
                "2026-06-24T23:30,52.001,-1.498,10\n")
    r = client.post(
        "/projects/stale-p/runs",
        params={"offline": True,
                "acknowledged_manifest_sha256": old_hash},
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "READINESS_ACK_REQUIRED"
    assert r.json()["detail"]["reason"] == "manifest_changed"


# ---- deeper diagnostics: field types, versions, spatial preview --------

def test_field_type_diagnostics_warn_per_row(projects):
    surveys = SURVEYS.replace("22:00", "8pm").replace(
        "12,2,0,11,2,0", "cool,2,0,11,2,0")
    obs = OBS + ("OBS-2,SV-1,Plecotus auritus,yesterday,"
                 "52.001,-1.498,far\n")
    make_project(projects, surveys=surveys, obs=obs)
    r = readiness.inspect_project("p")
    assert r["status"] == "ready_with_warnings"
    c = check(r, "field_types")
    assert c["status"] == "warning"
    fields = {(d["file"], d["row"], d["field"]) for d in r["diagnostics"]}
    assert ("surveys.csv", 2, "walk_start") in fields
    assert ("surveys.csv", 2, "weather_start_temp_c") in fields
    assert ("observations.csv", 3, "datetime") in fields
    assert ("observations.csv", 3, "uncertainty_m") in fields
    for d in r["diagnostics"]:
        assert d["status"] == "warning"
        assert d["message"] and d["correction"]


def test_qualitative_weather_values_are_not_numeric_errors(projects):
    # "overcast" in a conditions column must not be flagged as a bad number.
    surveys = SURVEYS.replace(
        "weather_notes", "weather_start_conditions,weather_end_conditions,"
                         "weather_notes").replace(
        "dry\n", "overcast,dry\n")
    make_project(projects, surveys=surveys)
    r = readiness.inspect_project("p")
    assert check(r, "field_types")["status"] == "passed"


def test_spatial_preview_lists_unplottable_rows(projects):
    obs = OBS + ("OBS-2,SV-1,Pipistrellus pygmaeus,2026-06-24T23:05,"
                 "999,-1.498,10\n"
                 "OBS-3,SV-1,Pipistrellus pygmaeus,2026-06-24T23:06,"
                 ",-1.497,10\n")
    make_project(projects, obs=obs)
    r = readiness.inspect_project("p")
    sp = r["spatial_preview"]
    assert sp["point_count"] == 1
    assert [p["id"] for p in sp["points"]] == ["OBS-1"]
    assert {u["id"] for u in sp["unplottable"]} == {"OBS-2", "OBS-3"}
    for u in sp["unplottable"]:
        assert u["row"] and u["correction"]
    assert sp["boundary"]["type"] == "Polygon"
    assert sp["boundary_file"] == "boundary.geojson"


def test_file_version_history_and_manifest_drift(projects):
    make_project(projects)
    # Two recorded uploads of the same path with different content.
    store.put("fileops:p", "file_audit", "e1",
              {"action": "upload", "path": "observations.csv",
               "sha256": "a" * 64, "bytes": 10, "at": "t1"})
    store.put("fileops:p", "file_audit", "e2",
              {"action": "upload", "path": "observations.csv",
               "sha256": "b" * 64, "bytes": 11, "at": "t2"})
    # An approved earlier run whose manifest differs from the live files.
    store.put("run-old", "meta", "project", {"folder": "p"})
    store.put("run-old", "meta", "approval", {"decision": "approve"})
    store.put("run-old", "meta", "evidence_manifest",
              {"files": {"observations.csv": {"sha256": "c" * 64},
                         "old-evidence.csv": {"sha256": "d" * 64}},
               "manifest_sha256": "x"})
    r = readiness.inspect_project("p")
    c = check(r, "file_history")
    assert c["status"] == "warning"
    assert "observations.csv" in c["message"]
    assert "run-old" in c["message"]
    fields = {(d.get("file"), d.get("field")) for d in r["diagnostics"]}
    assert ("observations.csv", "sha256") in fields
    assert (None, "manifest") in fields


def test_no_history_is_silent(projects):
    make_project(projects)
    r = readiness.inspect_project("p")
    assert check(r, "file_history")["status"] == "passed"
    assert r["diagnostics"] == []
