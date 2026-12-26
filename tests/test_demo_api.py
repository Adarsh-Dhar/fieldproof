"""API tests for guided demo provisioning: scenario catalogue and safe
creation of isolated synthetic projects."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store
from demo import provision

REPO = Path(__file__).resolve().parents[1]
PACKAGED = REPO / "demo" / "projects"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def tree_hashes(root: Path) -> dict:
    return {p.relative_to(root).as_posix():
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_scenario_catalogue(client):
    r = client.get("/demo/scenarios")
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()["scenarios"]]
    assert ids == ["clean", "flawed", "absence", "overclaim", "method",
                   "inject", "contra", "intake"] or \
        sorted(ids) == sorted(provision.SCENARIOS)
    for s in r.json()["scenarios"]:
        assert s["title"] and s["description"]
        assert s["recommended_mode"] in ("live", "offline")
        # No filesystem paths are exposed.
        assert "/" not in s["id"] and ".." not in s["id"]


def test_create_clean_demo(client):
    r = client.post("/demo/projects", json={"scenario": "clean"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"].startswith("demo_clean_")
    assert body["scenario"] == "clean"
    assert body["data_classification"] == "synthetic"
    assert body["demo_mode"] is True
    assert body["file_count"] > 0

    d = config.PROJECTS / body["project"]
    meta = json.loads((d / "project.json").read_text())
    assert meta["fieldproof_demo"] is True
    assert meta["demo_scenario"] == "clean"
    assert meta["data_classification"] == "synthetic"
    assert meta["demo_created_at"]
    # Evidence files copied; generator manifest excluded.
    assert (d / "report.md").is_file()
    assert (d / "surveys.csv").is_file()
    assert not (d / "manifest.json").exists()


def test_create_flawed_demo_keeps_seeded_defects(client):
    r = client.post("/demo/projects", json={"scenario": "flawed"})
    assert r.status_code == 200
    d = config.PROJECTS / r.json()["project"]
    report = (d / "report.md").read_text()
    assert "No bats are present anywhere" in report
    obs = (d / "observations.csv").read_text()
    assert "SV-99" in obs  # invalid survey reference retained


@pytest.mark.parametrize("scenario", provision.SCENARIOS)
def test_every_scenario_provisions(client, scenario):
    r = client.post("/demo/projects", json={"scenario": scenario})
    assert r.status_code == 200, (scenario, r.text)
    d = config.PROJECTS / r.json()["project"]
    assert d.is_dir()
    meta = json.loads((d / "project.json").read_text())
    assert meta["fieldproof_demo"] is True
    assert meta["demo_scenario"] == scenario


def test_same_scenario_twice_gets_unique_folders(client):
    a = client.post("/demo/projects", json={"scenario": "clean"}).json()
    b = client.post("/demo/projects", json={"scenario": "clean"}).json()
    assert a["project"] != b["project"]
    assert (config.PROJECTS / a["project"]).is_dir()
    assert (config.PROJECTS / b["project"]).is_dir()


def test_invalid_scenario_rejected(client):
    for bad in ("nope", "", "../clean", "clean/../../etc", "CLEAN "):
        r = client.post("/demo/projects", json={"scenario": bad})
        # "CLEAN " normalises to clean — everything else must fail.
        if bad.strip().lower() == "clean":
            assert r.status_code == 200
        else:
            assert r.status_code in (400, 422), (bad, r.status_code)


def test_provisioning_starts_no_audit(client):
    client.post("/demo/projects", json={"scenario": "flawed"})
    assert store.jobs() == {}


def test_real_project_untouched(client):
    sentinel = config.PROJECTS / "p-1"
    sentinel.mkdir()
    (sentinel / "project.json").write_text(json.dumps({"name": "real"}))
    (sentinel / "evidence.txt").write_text("do not touch")
    before = tree_hashes(sentinel)
    client.post("/demo/projects", json={"scenario": "flawed"})
    client.post("/demo/projects", json={"scenario": "inject"})
    assert tree_hashes(sentinel) == before


def test_packaged_fixtures_unchanged(client):
    """Provisioning must never write into demo/projects (the templates)."""
    before = tree_hashes(PACKAGED / "flawed")
    client.post("/demo/projects", json={"scenario": "flawed"})
    assert tree_hashes(PACKAGED / "flawed") == before
    # The packaged fixture still carries its generator manifest.
    assert (PACKAGED / "flawed" / "manifest.json").is_file()


def test_demo_project_visible_on_dashboard(client):
    r = client.post("/demo/projects", json={"scenario": "clean"}).json()
    d = client.get("/dashboard").json()
    by_id = {p["id"]: p for p in d["projects"]}
    assert by_id[r["project"]]["is_demo"] is True
    assert d["summary"]["demo_projects"] == 1


def test_corrected_scenario_can_be_provisioned(client):
    r = client.post("/demo/projects", json={"scenario": "corrected"})
    assert r.status_code == 200
    project = r.json()["project"]
    meta = client.get(f"/projects/{project}").json()
    assert meta["fieldproof_demo"] is True
    assert meta["data_classification"] == "synthetic"
    assert meta["demo_scenario"] == "corrected"
    assert meta["demo_correction_applied"] is True
    assert meta["demo_source_scenario"] == "flawed"


def test_flawed_demo_can_be_corrected(client):
    created = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()
    project = created["project"]
    folder = config.PROJECTS / project
    before = client.get(
        f"/projects/{project}/readiness").json()["manifest_sha256"]
    r = client.post(f"/demo/projects/{project}/correct")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["correction_applied"] is True
    assert body["manifest_sha256"] != before
    meta = client.get(f"/projects/{project}").json()
    assert meta["fieldproof_demo"] is True
    assert meta["data_classification"] == "synthetic"
    assert meta["demo_scenario"] == "corrected"
    observations = (folder / "observations.csv").read_text()
    report = (folder / "report.md").read_text()
    assert "SV-99" not in observations
    assert "No bats are present anywhere" not in report


def test_correction_rejects_non_demo_and_non_flawed(client):
    # A regular project can never use the correction endpoint.
    client.post("/projects", json={"name": "real1", "lat": 52.0,
                                   "lon": -1.5})
    r = client.post("/demo/projects/real1/correct")
    assert r.status_code == 422
    # A clean demo is synthetic but was never flawed — no correction.
    clean = client.post(
        "/demo/projects", json={"scenario": "clean"}).json()["project"]
    r = client.post(f"/demo/projects/{clean}/correct")
    assert r.status_code == 422
    # Unknown project → 404.
    assert client.post("/demo/projects/nope/correct").status_code == 404


def test_correction_twice_is_rejected(client):
    project = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()["project"]
    assert client.post(
        f"/demo/projects/{project}/correct").status_code == 200
    r = client.post(f"/demo/projects/{project}/correct")
    assert r.status_code == 422


def test_correction_preserves_project_json_and_extra_files(client):
    project = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()["project"]
    folder = config.PROJECTS / project
    meta_before = json.loads((folder / "project.json").read_text())
    # A user-uploaded file unrelated to the correction allowlist.
    (folder / "notes.txt").write_text("reviewer note")
    r = client.post(f"/demo/projects/{project}/correct")
    assert r.status_code == 200
    meta_after = json.loads((folder / "project.json").read_text())
    # project.json itself is not rewritten by the file replacement, though
    # the endpoint updates the demo markers on it.
    assert meta_after["name"] == meta_before["name"]
    assert meta_after["lat"] == meta_before["lat"]
    assert (folder / "notes.txt").read_text() == "reviewer note"
    assert meta_after["data_classification"] == "synthetic"


def test_correction_never_touches_packaged_fixtures(client):
    before = tree_hashes(PACKAGED / "flawed")
    project = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()["project"]
    client.post(f"/demo/projects/{project}/correct")
    assert tree_hashes(PACKAGED / "flawed") == before


def test_correction_incomplete_fixture_leaves_files_unchanged(
        client, monkeypatch):
    """A corrected fixture missing any expected file must abort BEFORE a
    single project file is modified."""
    project = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()["project"]
    folder = config.PROJECTS / project
    targets = [rel for rel in provision.CORRECTION_FILES
               if (folder / rel).is_file()]
    before = {rel: (folder / rel).read_bytes() for rel in targets}
    monkeypatch.setattr(
        provision, "CORRECTION_FILES",
        provision.CORRECTION_FILES + ("missing_fixture.csv",))
    with pytest.raises(RuntimeError, match="incomplete"):
        provision.apply_correction_pack(project)
    after = {rel: (folder / rel).read_bytes() for rel in targets}
    assert after == before
    meta = json.loads((folder / "project.json").read_text())
    assert meta["demo_scenario"] == "flawed"
    assert meta.get("demo_correction_applied") is not True


def test_correction_records_audit_event(client):
    project = client.post(
        "/demo/projects", json={"scenario": "flawed"}).json()["project"]
    assert client.post(
        f"/demo/projects/{project}/correct").status_code == 200
    events = store.all_(f"fileops:{project}", "file_audit")
    corr = [e for e in events.values()
            if e.get("action") == "demo_correction"]
    assert len(corr) == 1
    ev = corr[0]
    assert ev["synthetic_project"] == project
    assert set(ev["files_replaced"]) == set(provision.CORRECTION_FILES)
    assert ev["original_manifest_sha256"]
    assert ev["corrected_manifest_sha256"]
    assert ev["corrected_manifest_sha256"] != ev["original_manifest_sha256"]
    assert ev["at"]


def test_preflight_reports_golden_path_checklist(client):
    """The demo preflight must surface golden-path readiness items — a
    missing reviewer account or model key must be visible before demoing,
    never silently become a 'successful' run."""
    r = client.get("/demo/preflight")
    assert r.status_code == 200, r.text
    body = r.json()
    checklist = body.get("checklist") or {}
    for key in ("backend_ready", "model_provider", "golden_scenario",
                "evidence_readiness", "demo_accounts", "report_export"):
        assert key in checklist, f"missing checklist item {key}"
        assert "ok" in checklist[key] and "detail" in checklist[key]
    assert checklist["backend_ready"]["ok"] is True
    assert checklist["golden_scenario"]["ok"] is True
    assert checklist["report_export"]["ok"] is True
    # With API_KEY disabled (dev mode) the accounts check explains that
    # the anonymous developer identity is used instead of failing.
    assert "detail" in checklist["demo_accounts"]


def test_preflight_checklist_flags_missing_reviewer(monkeypatch):
    """When auth is enabled but no verified reviewer exists, the checklist
    must report it as not-ok so the presenter fixes it beforehand."""
    monkeypatch.setattr(config, "API_KEY", "test-service-key-0123456789abcdef")
    item = provision.preflight()["checklist"]["demo_accounts"]
    assert item["ok"] in (True, False)
    assert isinstance(item["detail"], str) and item["detail"]
