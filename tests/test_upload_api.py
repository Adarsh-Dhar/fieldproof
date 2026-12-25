"""API-level tests for the upload endpoint's mode enforcement and the
authenticated delete-file endpoint."""
import io

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    # bypass auth for these tests regardless of FIELDPROOF_API_KEY
    monkeypatch.setattr(api, "API_KEY", "")
    c = TestClient(api.app)
    c.post("/projects", json={"name": "p1", "lat": 52.0, "lon": -1.5})
    return c


def upload(c, name, data=b"x", mode="evidence", filename=None):
    return c.post("/projects/p1/files",
                  files={"file": (filename or name, io.BytesIO(data),
                                  "application/octet-stream")},
                  data={"upload_mode": mode})


PDF = b"%PDF-1.4 fake"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_healthz_reports_backend_build(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["backend"]["version"]
    assert "build_sha" in body["backend"]


def test_photos_mode_rejects_non_images(client):
    for name in ("notes.md", "data.json", "script.py", "config.env",
                 "settings.yml", "report.pdf", "obs.csv"):
        r = upload(client, name, b"content", mode="photos")
        assert r.status_code == 400, (name, r.text)
        assert r.json()["detail"]["code"] == "INVALID_PHOTO_TYPE"
    # databases are rejected earlier as protected runtime files
    r = upload(client, "app.db", b"content", mode="photos")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "PROTECTED_FILE"


def test_photos_mode_accepts_real_images(client):
    r = upload(client, "a.png", PNG, mode="photos", filename="photos/a.png")
    assert r.status_code == 200, r.text
    assert r.json()["stored"] == "photos/a.png"
    r = upload(client, "a.png", PNG, mode="photos", filename="photos/a.png")
    assert r.status_code == 409  # duplicate path handling still works


def test_photos_mode_rejects_fake_image_signature(client):
    r = upload(client, "fake.jpg", b"not really a jpeg", mode="photos")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "INVALID_IMAGE_CONTENT"


def test_evidence_mode_accepts_documents_and_images(client):
    assert upload(client, "report.pdf", PDF).status_code == 200
    assert upload(client, "data.geojson", b"{}").status_code == 200
    assert upload(client, "photo.png", PNG).status_code == 200
    assert upload(client, "readme.txt", b"hi").status_code == 200


def test_evidence_mode_rejects_source_files(client):
    for name in ("script.py", "app.db", "config.env", "dump.sqlite"):
        r = upload(client, name, b"x")
        assert r.status_code == 400, (name, r.text)
        assert r.json()["detail"]["code"] in (
            "UNSUPPORTED_FILE_TYPE", "PROTECTED_FILE")


def test_invalid_upload_mode_rejected(client):
    r = upload(client, "a.png", PNG, mode="everything")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_UPLOAD_MODE"


def test_hidden_and_project_files_rejected(client):
    r = upload(client, ".env", b"SECRET=1", mode="evidence",
               filename=".env")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "HIDDEN_FILE"
    # project.json at root already exists (409); a nested copy hits the
    # protected-name check instead
    r = upload(client, "project.json", b"{}", mode="evidence",
               filename="docs/project.json")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "PROTECTED_FILE"
    r = upload(client, "x", b"{}", filename="sub/.hidden/data.json")
    assert r.status_code == 400


def test_duplicate_and_delete_flow(client):
    assert upload(client, "a.txt", b"hello").status_code == 200
    r = upload(client, "a.txt", b"again")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ALREADY_EXISTS"

    # delete requires confirmation
    r = client.request("DELETE", "/projects/p1/files",
                       json={"path": "a.txt", "confirm": False})
    assert r.status_code == 400
    r = client.request("DELETE", "/projects/p1/files",
                       json={"path": "a.txt", "confirm": True})
    assert r.status_code == 200
    assert r.json()["deleted"] == "a.txt"
    # file is gone and an audit record exists
    files = client.get("/projects/p1/files").json()
    assert all(f["path"] != "a.txt" for f in files)
    audits = api.store.all_("fileops:p1", "file_audit")
    actions = sorted(a["action"] for a in audits.values())
    assert actions == ["delete", "upload"]
    up = next(a for a in audits.values() if a["action"] == "upload")
    assert up["path"] == "a.txt" and len(up["sha256"]) == 64
    # cannot delete project metadata or escape the project
    r = client.request("DELETE", "/projects/p1/files",
                       json={"path": "project.json", "confirm": True})
    assert r.status_code == 400
    r = client.request("DELETE", "/projects/p1/files",
                       json={"path": "../escape.txt", "confirm": True})
    assert r.status_code in (400, 404)


def test_update_project_metadata(client):
    before = client.get("/projects/p1").json()
    assert before["name"] == "p1"

    body = {**before, "name": "Renamed site", "lat": 51.5, "lon": -0.1,
            "as_of": "2026-06-30", "required_seasons": ["summer"],
            "data_classification": "real"}
    r = client.put("/projects/p1", json=body)
    assert r.status_code == 200, r.text
    after = client.get("/projects/p1").json()
    assert after["name"] == "Renamed site"
    assert after["lat"] == 51.5 and after["required_seasons"] == ["summer"]

    # validators still apply
    r = client.put("/projects/p1", json={**after, "jurisdiction": "Scotland"})
    assert r.status_code == 422
    r = client.put("/projects/p1", json={**after, "required_seasons": ["monsoon"]})
    assert r.status_code == 422
    # unknown project and folder-name immutability
    assert client.put("/projects/nope", json=body).status_code == 404
    assert client.get("/projects").json() == ["p1"]

    # change is audit-trailed
    audits = api.store.all_("fileops:p1", "file_audit")
    upd = [v for v in audits.values() if v["action"] == "update_metadata"]
    assert upd and upd[0]["before"]["name"] == "p1"


def test_editing_demo_metadata_preserves_synthetic_markers(client):
    created = client.post(
        "/demo/projects",
        json={"scenario": "flawed"},
    ).json()
    project = created["project"]
    before = client.get(f"/projects/{project}").json()
    body = {
        **before,
        "name": "Edited demonstration site",
        "lat": 51.5,
        "lon": -0.1,
        "data_classification": "real",
    }
    r = client.put(f"/projects/{project}", json=body)
    assert r.status_code == 200
    after = client.get(f"/projects/{project}").json()
    assert after["name"] == "Edited demonstration site"
    assert after["fieldproof_demo"] is True
    assert after["demo_scenario"] == "flawed"
    assert after["demo_version"] == before["demo_version"]
    assert after["demo_created_at"] == before["demo_created_at"]
    assert after["data_classification"] == "synthetic"
