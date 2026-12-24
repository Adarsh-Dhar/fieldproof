"""Tests for GET /runs/{run_id}/map — the run-scoped Evidence Map payload.

Runs are built by ingest + the deterministic checks only (no ADK agents),
which is everything the map endpoint reads: meta.geo, observations,
findings and the evidence manifest.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, checks, config, ingest, store

ORIG_ROOT = make_demo.ROOT


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("mapenv")
    old_projects, old_output = config.PROJECTS, config.OUTPUT
    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    make_demo.ROOT = tmp / "projects"
    make_demo.make("flawed", True)
    make_demo.make("clean", False)
    yield tmp
    config.PROJECTS, config.OUTPUT = old_projects, old_output
    make_demo.ROOT = ORIG_ROOT


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def build_run(project: str, run_id: str) -> str:
    """Ingest a demo project and run the deterministic checks, storing
    findings exactly as the audit pipeline does."""
    ingest.ingest(run_id, project)
    for name, fn in checks.CHECKS.items():
        for f in fn(run_id):
            store.put(run_id, "finding", f["id"], f)
    return run_id


@pytest.fixture(scope="module")
def flawed_run(env):
    return build_run("flawed", "map-flawed-1")


@pytest.fixture(scope="module")
def clean_run(env):
    return build_run("clean", "map-clean-1")


def coords_of(geom):
    """Yield every [x, y] pair in a GeoJSON geometry."""
    if isinstance(geom, (list, tuple)):
        if len(geom) >= 2 and all(isinstance(v, (int, float)) for v in geom[:2]):
            yield geom[0], geom[1]
        else:
            for child in geom:
                yield from coords_of(child)


def test_map_endpoint_returns_run_snapshot(client, flawed_run):
    r = client.get(f"/runs/{flawed_run}/map")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_id"] == flawed_run
    assert body["project"] == "flawed"
    assert body["crs"] == "EPSG:4326"
    assert body["manifest_sha256"]
    for key in ("boundary", "habitats", "planned_route",
                "survey_tracks", "observations", "coverage_gaps"):
        assert body["layers"][key]["type"] == "FeatureCollection"


def test_unknown_run_returns_404(client):
    assert client.get("/runs/no-such-run/map").status_code == 404


def test_layer_counts_flawed(client, flawed_run):
    layers = client.get(f"/runs/{flawed_run}/map").json()["layers"]
    assert len(layers["boundary"]["features"]) == 1
    assert len(layers["habitats"]["features"]) == 4
    assert len(layers["planned_route"]["features"]) == 4
    assert len(layers["survey_tracks"]["features"]) == 3  # flawed: last segment missing
    assert len(layers["observations"]["features"]) == 3
    assert len(layers["coverage_gaps"]["features"]) >= 1


def test_layer_counts_clean(client, clean_run):
    body = client.get(f"/runs/{clean_run}/map").json()
    layers = body["layers"]
    assert len(layers["boundary"]["features"]) == 1
    assert len(layers["habitats"]["features"]) == 4
    assert len(layers["planned_route"]["features"]) == 4
    assert len(layers["survey_tracks"]["features"]) == 4
    assert len(layers["observations"]["features"]) == 3
    assert layers["coverage_gaps"]["features"] == []
    assert body["unlocated_observations"] == []


def test_observation_coordinates_are_lon_lat(client, flawed_run):
    obs = client.get(f"/runs/{flawed_run}/map").json()["layers"]["observations"]
    assert obs["features"], "expected observation points"
    for feat in obs["features"]:
        lon, lat = feat["geometry"]["coordinates"]
        # Willowmere fixture sits near 52.0N, 1.5W — UTM metres would be
        # hundreds of thousands and must never reach the map payload.
        assert -180 <= lon <= 180 and -90 <= lat <= 90
        assert 51.9 < lat < 52.1 and -1.6 < lon < -1.4
        assert feat["properties"]["lon"] == pytest.approx(lon)
        assert feat["properties"]["lat"] == pytest.approx(lat)


def test_coverage_gap_geometry_is_wgs84(client, flawed_run):
    gaps = client.get(f"/runs/{flawed_run}/map").json()["layers"]["coverage_gaps"]
    route_gaps = [f for f in gaps["features"]
                  if f["properties"].get("kind") == "route_discrepancy"]
    assert route_gaps, "expected a route discrepancy overlay"
    for feat in route_gaps:
        assert feat["properties"]["finding_id"]
        for x, y in coords_of(feat["geometry"]["coordinates"]):
            assert -180 <= x <= 180 and -90 <= y <= 90, \
                f"projected coordinates leaked into map payload: {x}, {y}"
            assert 51.9 < y < 52.1 and -1.6 < x < -1.4


def test_route_gap_overlaps_planned_route(client, flawed_run):
    """The WGS84 unmatched geometry must still sit on the planned route —
    i.e. the inverse transform round-trips correctly."""
    body = client.get(f"/runs/{flawed_run}/map").json()
    gaps = [f for f in body["layers"]["coverage_gaps"]["features"]
            if f["properties"].get("kind") == "route_discrepancy"]
    route = body["layers"]["planned_route"]["features"]
    route_coords = [tuple(c) for f in route for c in coords_of(f["geometry"]["coordinates"])]
    gap_coords = [tuple(c) for f in gaps for c in coords_of(f["geometry"]["coordinates"])]
    # every gap vertex should be near some planned-route vertex
    for gx, gy in gap_coords:
        assert any(abs(gx - rx) < 0.001 and abs(gy - ry) < 0.001
                   for rx, ry in route_coords), f"gap vertex {(gx, gy)} off-route"


def test_feature_provenance(client, flawed_run):
    layers = client.get(f"/runs/{flawed_run}/map").json()["layers"]
    for name in ("boundary", "habitats", "planned_route", "survey_tracks"):
        for feat in layers[name]["features"]:
            prov = feat["properties"]["_fieldproof"]
            assert prov["source_evidence_id"] == f"GEO-{name}"
            assert prov["source_file"].endswith(".geojson")
            assert len(prov["file_sha256"]) == 64
            assert "feature_index" in prov


def test_finding_links_in_payload(client, flawed_run):
    body = client.get(f"/runs/{flawed_run}/map").json()
    related_ids = {f["id"] for f in body["related_findings"]}
    # coverage findings and the OBS-3 integrity finding must be reachable
    assert any(f["rule"] == "GEO-ROUTE-DISCREPANCY"
               for f in body["related_findings"])
    obs3 = next(f for f in body["layers"]["observations"]["features"]
                if f["properties"].get("id") == "OBS-3")
    assert obs3["properties"]["survey_id"] == "SV-99"
    assert obs3["properties"]["related_findings"], \
        "OBS-3 should be linked to its invalid-survey finding"
    for fid in obs3["properties"]["related_findings"]:
        assert fid in related_ids or store.get(flawed_run, "finding", fid)


def test_unlocated_observations_reported(client, env):
    rid = "map-badcoords"
    ingest.ingest(rid, "clean")
    # corrupt one observation's coordinates directly in the snapshot
    obs = store.all_(rid, "observation")
    first = next(iter(obs))
    bad = dict(obs[first]); bad["lat"] = "not-a-number"; bad["lon"] = ""
    store.put(rid, "observation", first, bad)
    body = client.get(f"/runs/{rid}/map").json()
    assert any(o["id"] == first for o in body["unlocated_observations"])
    assert all(f["properties"].get("id") != first
               for f in body["layers"]["observations"]["features"])


def test_missing_geo_layer_warns_not_crashes(client, env):
    rid = "map-nogeo"
    ingest.ingest(rid, "clean")
    geo = store.get(rid, "meta", "geo")
    del geo["habitats"]
    store.put(rid, "meta", "geo", geo)
    r = client.get(f"/runs/{rid}/map")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["layers"]["habitats"]["features"] == []
    assert any("habitats" in w for w in body["warnings"])


def test_malformed_geojson_does_not_crash(client, env):
    rid = "map-badgeo"
    ingest.ingest(rid, "clean")
    geo = store.get(rid, "meta", "geo")
    geo["boundary"] = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": None},
        "not-a-feature",
        {"type": "Feature", "properties": {},
         "geometry": {"type": "Polygon", "coordinates": [[
             [-1.5, 52.0], [-1.4, 52.0], [-1.4, 52.1],
             [-1.5, 52.0]]]}}]}
    store.put(rid, "meta", "geo", geo)
    r = client.get(f"/runs/{rid}/map")
    assert r.status_code == 200, r.text
    body = r.json()
    # only the usable feature survives; the rest produced warnings
    assert len(body["layers"]["boundary"]["features"]) == 1
    assert body["warnings"]


def _bad_geo_run(client, env, name, geometry):
    rid = f"map-badgeom-{name}"
    ingest.ingest(rid, "clean")
    geo = store.get(rid, "meta", "geo")
    geo["boundary"] = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"ok": True},
         "geometry": {"type": "Polygon", "coordinates": [[
             [-1.5, 52.0], [-1.4, 52.0], [-1.4, 52.1],
             [-1.5, 52.0]]]}},
        {"type": "Feature", "properties": {"bad": True},
         "geometry": geometry}]}
    store.put(rid, "meta", "geo", geo)
    return client.get(f"/runs/{rid}/map").json()


def test_unsupported_geometry_type_skipped(client, env):
    body = _bad_geo_run(client, env, "type",
                        {"type": "Circle", "coordinates": [0, 0], "radius": 5})
    feats = body["layers"]["boundary"]["features"]
    assert len(feats) == 1
    assert feats[0]["properties"]["_fieldproof"]["feature_index"] == 0
    assert any("unsupported geometry type" in w for w in body["warnings"])


def test_out_of_range_coordinates_skipped(client, env):
    body = _bad_geo_run(client, env, "range",
                        {"type": "Point", "coordinates": [500000, 5700000]})
    feats = body["layers"]["boundary"]["features"]
    assert len(feats) == 1  # only the valid feature survives
    assert any("out-of-range" in w for w in body["warnings"])


def test_empty_and_unclosed_geometry_skipped(client, env):
    for name, geom in (
        ("empty", {"type": "LineString", "coordinates": []}),
        ("unclosed", {"type": "Polygon", "coordinates": [[
            [-1.5, 52.0], [-1.4, 52.0], [-1.4, 52.1], [-1.5, 52.05]]]}),
        ("notgeom", "garbage"),
    ):
        body = _bad_geo_run(client, env, name, geom)
        feats = body["layers"]["boundary"]["features"]
        assert len(feats) == 1, (name, feats)
        assert feats[0]["properties"]["_fieldproof"]["feature_index"] == 0
        assert body["warnings"], name


def test_legacy_utm_gap_geometry_not_rendered(client, env):
    """A finding whose unmatched_geometry lacks the EPSG:4326 tag must be
    skipped with a warning rather than plotted as if it were lon/lat."""
    rid = "map-legacy"
    ingest.ingest(rid, "flawed")
    store.put(rid, "finding", "LEGACY-1", {
        "id": "LEGACY-1", "node": "coverage", "rule": "GEO-ROUTE-DISCREPANCY",
        "subject": "planned_route[0]", "severity": "medium", "status": "failed",
        "message": "old run stored projected geometry",
        "evidence": ["GEO-planned_route"],
        "unmatched_geometry": {"type": "Polygon", "coordinates": [
            [[400000, 5700000], [400100, 5700000],
             [400100, 5700100], [400000, 5700000]]]},
        # no unmatched_geometry_crs — pre-fix finding
    })
    body = client.get(f"/runs/{rid}/map").json()
    kinds = [f["properties"].get("kind") for f in
             body["layers"]["coverage_gaps"]["features"]]
    assert "route_discrepancy" not in kinds or all(
        f["properties"].get("finding_id") != "LEGACY-1"
        for f in body["layers"]["coverage_gaps"]["features"])
    assert any("LEGACY-1" in w and "CRS" in w for w in body["warnings"])


def test_run_snapshot_isolation(client, flawed_run, clean_run):
    """Each run's map must come from its own snapshot — no cross-run leakage."""
    flawed = client.get(f"/runs/{flawed_run}/map").json()
    clean = client.get(f"/runs/{clean_run}/map").json()
    assert flawed["run_id"] != clean["run_id"]
    # flawed has 3 observations incl. OBS-3/SV-99; clean has a different set
    f_obs = {f["properties"].get("id")
             for f in flawed["layers"]["observations"]["features"]}
    c_obs = {f["properties"].get("id")
             for f in clean["layers"]["observations"]["features"]}
    assert f_obs == c_obs  # same synthetic ids…
    # …but the survey link differs per run snapshot
    f_obs3 = next(f for f in flawed["layers"]["observations"]["features"]
                  if f["properties"]["id"] == "OBS-3")
    c_obs3 = next(f for f in clean["layers"]["observations"]["features"]
                  if f["properties"]["id"] == "OBS-3")
    assert f_obs3["properties"]["survey_id"] == "SV-99"
    assert c_obs3["properties"]["survey_id"] == "SV-2"


def test_map_endpoint_is_read_only(client, clean_run):
    before_findings = len(store.all_(clean_run, "finding"))
    before_jobs = dict(store.jobs())
    r = client.get(f"/runs/{clean_run}/map")
    assert r.status_code == 200
    assert len(store.all_(clean_run, "finding")) == before_findings
    assert store.jobs() == before_jobs
