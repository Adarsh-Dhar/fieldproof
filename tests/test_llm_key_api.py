"""Tests for BYOK provider keys: encrypted secret storage, the
/settings/llm-key endpoints, and live-audit key resolution."""
import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, config, store
from fieldproof import secrets as secret_store


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(make_demo, "ROOT", tmp_path / "projects")
    make_demo.make("flawed", True)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return tmp_path


@pytest.fixture()
def client(sandbox, monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    yield TestClient(api.app)
    api._JOBS.clear()


@pytest.fixture(autouse=True)
def _clean_store():
    yield
    for scope in (api.DEPLOYMENT_KEY_SCOPE,
                  secret_store.user_scope("u1"),
                  secret_store.user_scope("u2")):
        secret_store.delete_llm_key(scope)


FAKE_KEY = "AQ.test-key-0123456789abcdefghijklmnop"


# ------------------------------------------------------------- secrets -----

def test_secret_roundtrip_is_encrypted_at_rest(sandbox):
    meta = secret_store.put_llm_key("user:u1", FAKE_KEY, actor="tester")
    assert meta["hint"].endswith(FAKE_KEY[-4:])
    assert "ciphertext" not in meta
    raw = store.get(secret_store._run("user:u1"), "secret",
                    secret_store.LLM_KEY)
    assert FAKE_KEY not in str(raw)
    assert secret_store.get_llm_key("user:u1") == FAKE_KEY
    assert secret_store.llm_key_meta("user:u1")["updated_by"] == "tester"
    assert secret_store.delete_llm_key("user:u1") is True
    assert secret_store.get_llm_key("user:u1") is None


def test_resolve_llm_key_prefers_personal_then_deployment_then_env(
        sandbox, monkeypatch):
    secret_store.put_llm_key("deployment", "DEPLOYMENT-KEY-0000000000000001")
    secret_store.put_llm_key("user:u1", "PERSONAL-KEY-000000000000000001")
    key, source = secret_store.resolve_llm_key("user:u1", "deployment")
    assert key == "PERSONAL-KEY-000000000000000001"
    assert source.startswith("byok:")
    key, source = secret_store.resolve_llm_key("user:u2", "deployment")
    assert key == "DEPLOYMENT-KEY-0000000000000001"
    secret_store.delete_llm_key("deployment")
    secret_store.delete_llm_key("user:u1")
    monkeypatch.setenv("GOOGLE_API_KEY", "ENV-KEY-0000000000000000000001")
    key, source = secret_store.resolve_llm_key("user:u1", "deployment")
    assert (key, source) == ("ENV-KEY-0000000000000000000001", "env")


# ------------------------------------------------------------------ API ----

def test_llm_key_status_unconfigured(client):
    r = client.get("/settings/llm-key")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["configured"] is False
    assert body["source"] == "none"


def test_put_get_delete_llm_key(client):
    r = client.put("/settings/llm-key", json={"api_key": FAKE_KEY})
    assert r.status_code == 200, r.text
    assert r.json()["stored"] is True
    # The key itself is never echoed back.
    assert FAKE_KEY not in r.text

    status = client.get("/settings/llm-key").json()
    assert status["configured"] is True
    assert status["source"] == "deployment"  # anonymous dev identity
    assert status["hint"].endswith(FAKE_KEY[-4:])
    assert FAKE_KEY not in str(status)

    r = client.delete("/settings/llm-key")
    assert r.status_code == 200 and r.json()["removed"] is True
    assert client.get("/settings/llm-key").json()["configured"] is False


def test_put_llm_key_rejects_short_or_whitespace(client):
    assert client.put("/settings/llm-key",
                      json={"api_key": "short"}).status_code == 422
    assert client.put("/settings/llm-key",
                      json={"api_key": "has space in the middle 0123456789"}
                      ).status_code == 422


def _start_params(client, project="flawed", offline=False):
    """Query params for POST /projects/{p}/runs, acknowledging the current
    evidence manifest when readiness requires it."""
    r = client.get(f"/projects/{project}/readiness")
    sha = (r.json() or {}).get("manifest_sha256")
    params = {"offline": str(offline).lower()}
    if sha:
        params["acknowledged_manifest_sha256"] = sha
    return params


def test_live_audit_without_key_fails_fast(client):
    """A live audit start is refused up-front when no Gemini credential
    exists anywhere — before the project slot is even reserved."""
    r = client.post("/projects/flawed/runs",
                    params=_start_params(client, offline=False))
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "LLM_KEY_MISSING"
    assert store.active_job_for_project("flawed") is None


def test_live_audit_uses_stored_byok_key(client, monkeypatch):
    """The resolved BYOK key reaches cli.audit as api_key."""
    client.put("/settings/llm-key", json={"api_key": FAKE_KEY})
    seen = {}

    async def fake_audit(project, **kwargs):
        seen.update(kwargs)
        return {"run_id": "fake", "decision": "pending"}

    monkeypatch.setattr(api.cli, "audit", fake_audit)
    r = client.post("/projects/flawed/runs",
                    params=_start_params(client, offline=False))
    assert r.status_code == 200, r.text
    # Wait for the worker thread to settle so the job record is terminal.
    job = api._JOBS[r.json()["run_id"]]
    job["done"].wait(timeout=10)
    assert seen.get("api_key") == FAKE_KEY


def test_offline_audit_needs_no_key(client, monkeypatch):
    async def fake_audit(project, **kwargs):
        return {"run_id": "fake-offline", "decision": "pending"}

    monkeypatch.setattr(api.cli, "audit", fake_audit)
    r = client.post("/projects/flawed/runs",
                    params=_start_params(client, offline=True))
    assert r.status_code == 200, r.text
    api._JOBS[r.json()["run_id"]]["done"].wait(timeout=10)
