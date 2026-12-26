"""Tests for evidence.precise_locations enforcement.

Precise bat-observation coordinates must never reach callers whose role
lacks the permission — not through the map, the trace graph, evidence
records, coordinate-bearing source files, PDF exports or the evidence ZIP.
"""
import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, checks, config, ingest, store
from fieldproof.auth import sessions as auth_sessions
from fieldproof.auth import users as auth_users

ORIG_ROOT = make_demo.ROOT
API_KEY = "k" * 40


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("geoenv")
    old_projects, old_output = config.PROJECTS, config.OUTPUT
    old_key = api.API_KEY
    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    api.API_KEY = API_KEY
    make_demo.ROOT = tmp / "projects"
    make_demo.make("flawed", True)
    # Role accounts are created once — the auth store lives in the
    # module-scoped OUTPUT database.
    tokens = {}
    for name, role, creds in (
            ("admin", "administrator", "verified"),
            ("pm", "project_manager", "unverified"),
            ("eco_v", "ecologist_reviewer", "verified"),
            ("eco_u", "ecologist_reviewer", "unverified"),
            ("ro", "read_only_auditor", "unverified")):
        u = auth_users.create_user(
            full_name=name, email=f"{name}@geo.test",
            password="correct-horse-1234", role=role)
        if creds != "unverified":
            auth_users.set_credentials_status(
                u["user_id"], creds, verified_by="admin")
        tokens[name] = auth_sessions.create_session(u)["token"]
    yield {"dir": tmp, "tokens": tokens}
    config.PROJECTS, config.OUTPUT = old_projects, old_output
    api.API_KEY = old_key
    make_demo.ROOT = ORIG_ROOT


@pytest.fixture(scope="module")
def run_id(env):
    rid = "geo-run-1"
    ingest.ingest(rid, "flawed")
    for name, fn in checks.CHECKS.items():
        for f in fn(rid):
            store.put(rid, "finding", f["id"], f)
    return rid


@pytest.fixture()
def tokens(env):
    return env["tokens"]


def _get(path, token):
    return TestClient(api.app).get(
        path, headers={"Authorization": f"Bearer {token}"})


def _obs_coords(body):
    return [f["geometry"]["coordinates"]
            for f in body["layers"]["observations"]["features"]]


# ------------------------------------------------------------------ map ----

def test_map_redacts_observations_for_read_only(run_id, tokens):
    precise = _get(f"/runs/{run_id}/map",
                   tokens["admin"]).json()
    redacted = _get(f"/runs/{run_id}/map", tokens["ro"]).json()
    assert precise["precise_locations"] is True
    assert redacted["precise_locations"] is False
    p_coords = _obs_coords(precise)
    r_coords = _obs_coords(redacted)
    assert p_coords and r_coords
    for (plon, plat), (rlon, rlat) in zip(p_coords, r_coords):
        # redacted values sit on a ~0.01-degree grid and never equal the
        # precise observation point
        assert rlat == round(plat, 2) and rlon == round(plon, 2)
        assert (rlat, rlon) != (plat, plon) or \
            (round(plat, 2) == plat and round(plon, 2) == plon)
    feat = redacted["layers"]["observations"]["features"][0]
    assert feat["properties"]["precise_redacted"] is True
    # site geography stays available
    assert redacted["layers"]["boundary"]["features"]
    assert redacted["layers"]["habitats"]["features"]


def test_map_redaction_by_role(run_id, tokens):
    for who in ("pm", "eco_u", "ro"):
        body = _get(f"/runs/{run_id}/map", tokens[who]).json()
        assert body["precise_locations"] is False, who
        for f in body["layers"]["observations"]["features"]:
            assert f["properties"]["precise_redacted"] is True
    for who in ("admin", "eco_v"):
        body = _get(f"/runs/{run_id}/map", tokens[who]).json()
        assert body["precise_locations"] is True, who


# ---------------------------------------------------------------- trace ----

def test_trace_redacts_observation_summaries(run_id, tokens):
    precise = _get(f"/runs/{run_id}/trace", tokens["admin"]).json()
    redacted = _get(f"/runs/{run_id}/trace", tokens["ro"]).json()
    p_obs = [n for n in precise["nodes"] if n["kind"] == "observation"]
    r_obs = [n for n in redacted["nodes"] if n["kind"] == "observation"]
    assert p_obs and r_obs
    for pn, rn in zip(p_obs, r_obs):
        assert rn["summary"]["lat"] == round(float(pn["summary"]["lat"]), 2)
        assert rn["summary"]["lon"] == round(float(pn["summary"]["lon"]), 2)


# ------------------------------------------------------------ evidence -----

def test_evidence_record_redacts_coordinates(run_id, tokens):
    r = _get(f"/runs/{run_id}/evidence/OBS-1", tokens["ro"])
    assert r.status_code == 200
    precise = _get(f"/runs/{run_id}/evidence/OBS-1",
                   tokens["admin"]).json()
    body = r.json()
    # redacted copy sits on the ~1 km grid; admin keeps full precision
    assert float(body["lat"]) == round(float(precise["lat"]), 2)
    assert float(body["lon"]) == round(float(precise["lon"]), 2)
    obs = next(iter(store.all_(run_id, "observation").values()))
    assert float(precise["lat"]) == pytest.approx(float(obs["lat"]))


# ---------------------------------------------------------- source files ---

def _manifest_paths(run_id):
    man = store.get(run_id, "meta", "evidence_manifest") or {}
    return sorted((man.get("files") or {}).keys())


def test_coordinate_bearing_source_file_blocked(run_id, tokens):
    paths = _manifest_paths(run_id)
    obs_csv = next(p for p in paths if p.endswith("observations.csv"))
    # read-only auditor and unverified ecologist: denied
    for who in ("ro", "eco_u", "pm"):
        r = _get(f"/runs/{run_id}/source/{obs_csv}", tokens[who])
        assert r.status_code == 403, (who, r.status_code, r.text)
    # verified ecologist and admin: allowed
    for who in ("admin", "eco_v"):
        r = _get(f"/runs/{run_id}/source/{obs_csv}", tokens[who])
        assert r.status_code == 200, (who, r.status_code, r.text)
        assert b"52.0" in r.content or b"lat" in r.content


def test_non_coordinate_source_file_still_readable(run_id, tokens):
    paths = _manifest_paths(run_id)
    # surveys.csv has no coordinate columns — every evidence.read role may
    # open it (all roles hold evidence.read).
    surveys = next(p for p in paths if p.endswith("surveys.csv"))
    r = _get(f"/runs/{run_id}/source/{surveys}", tokens["ro"])
    assert r.status_code == 200, r.text


# ----------------------------------------------------------------- PDF -----

def test_pdf_precise_flag_requires_permission(run_id, tokens):
    # default PDF (no precise observations) needs only reports.export
    r = _get(f"/runs/{run_id}/report.pdf", tokens["pm"])
    assert r.status_code != 403
    # explicitly requesting precise observation locations is gated
    for who in ("pm", "eco_u", "ro"):
        r = _get(f"/runs/{run_id}/report.pdf"
                 "?include_precise_observation_locations=true",
                 tokens[who])
        assert r.status_code == 403, (who, r.status_code)
    for who in ("admin", "eco_v"):
        r = _get(f"/runs/{run_id}/report.pdf"
                 "?include_precise_observation_locations=true",
                 tokens[who])
        assert r.status_code == 200, (who, r.status_code, r.text[:200])


# ------------------------------------------------------------- evidence ZIP -

def test_evidence_zip_requires_precise_locations(run_id, tokens):
    for who in ("ro", "pm", "eco_u"):
        r = _get(f"/runs/{run_id}/evidence.zip", tokens[who])
        assert r.status_code == 403, (who, r.status_code)
    for who in ("admin", "eco_v"):
        r = _get(f"/runs/{run_id}/evidence.zip", tokens[who])
        assert r.status_code == 200, (who, r.status_code)


# ------------------------------------------------------- access audit trail -

def test_sensitive_access_is_audited(run_id, tokens):
    _get(f"/runs/{run_id}/map", tokens["admin"])
    events = store.all_(run_id, "access_event")
    assert any(e.get("event") == "precise_map_access"
               and e.get("actor_role") == "administrator"
               for e in events.values())


def test_precise_evidence_read_is_audited(run_id, tokens):
    _get(f"/runs/{run_id}/evidence/OBS-1", tokens["admin"])
    events = store.all_(run_id, "access_event")
    hits = [e for e in events.values()
            if e.get("event") == "precise_evidence_access"]
    assert any(e.get("evidence_id") == "OBS-1"
               and e.get("actor_role") == "administrator" for e in hits)
    # A redacted read is not a sensitive access and records nothing.
    _get(f"/runs/{run_id}/evidence/OBS-1", tokens["ro"])
    events = store.all_(run_id, "access_event")
    assert sum(1 for e in events.values()
               if e.get("event") == "precise_evidence_access") == len(hits)


# ------------------------------------------------------- service identity --

def test_service_key_cannot_reach_precise_locations(run_id):
    """The shared API key must not retrieve precise observations, original
    coordinate-bearing sources or raw evidence ZIPs."""
    c = TestClient(api.app)
    svc = {"X-API-Key": API_KEY}
    body = c.get(f"/runs/{run_id}/map", headers=svc)
    assert body.status_code == 200, body.text
    assert body.json()["precise_locations"] is False
    for f in body.json()["layers"]["observations"]["features"]:
        assert f["properties"]["precise_redacted"] is True
    # Evidence records come back redacted.
    r = c.get(f"/runs/{run_id}/evidence/OBS-1", headers=svc)
    assert r.status_code == 200
    obs = next(iter(store.all_(run_id, "observation").values()))
    assert float(r.json()["lat"]) == round(float(obs["lat"]), 2)
    # Coordinate-bearing source files and the raw ZIP are denied.
    obs_csv = next(p for p in _manifest_paths(run_id)
                   if p.endswith("observations.csv"))
    r = c.get(f"/runs/{run_id}/source/{obs_csv}", headers=svc)
    assert r.status_code == 403, (r.status_code, r.text)
    r = c.get(f"/runs/{run_id}/evidence.zip", headers=svc)
    assert r.status_code == 403, (r.status_code, r.text)
    # The denial is itself audited.
    events = store.all_(run_id, "access_event")
    assert any(e.get("event") == "coordinate_source_denied"
               and e.get("actor_id") == "service"
               for e in events.values())
