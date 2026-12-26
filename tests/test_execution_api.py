"""Tests for privacy-conscious, run-scoped execution observability."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, observability, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def test_execution_payload_is_ordered_and_aggregated(client):
    run = "execution-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    store.put(run, "meta", "runtime", {"mode": "live"})

    observability.emit(run, "agent_started", actor_type="agent",
                       actor="intake", operation_id="agent-1")
    observability.emit(run, "agent_attempt_started", actor_type="agent",
                       actor="intake", operation_id="agent-1", attempt=1)
    observability.emit(run, "agent_attempt_failed", actor_type="agent",
                       actor="intake", operation_id="agent-1", attempt=1,
                       error="HTTP 503 unavailable", retryable=True)
    observability.emit(run, "agent_retry", actor_type="agent",
                       actor="intake", operation_id="agent-1", attempt=1,
                       retryable=True, details={"delay_seconds": 2})
    observability.emit(run, "agent_attempt_started", actor_type="agent",
                       actor="intake", operation_id="agent-1", attempt=2)
    observability.emit(run, "agent_completed", actor_type="agent",
                       actor="intake", operation_id="agent-1", status="success",
                       duration_ms=1200, output_value={"claims": [{"id": "C01"}]})
    observability.emit(run, "tool_started", actor_type="tool",
                       actor="get_evidence", operation_id="tool-1")
    observability.emit(run, "tool_completed", actor_type="tool",
                       actor="get_evidence", operation_id="tool-1",
                       duration_ms=12, output_value={"OBS-1": {"lat": 52.1}})

    response = client.get(f"/runs/{run}/execution")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["run_id"] == run
    assert body["mode"] == "live"
    assert body["summary"]["agent_operations"] == 1
    assert body["summary"]["agent_attempts"] == 2
    assert body["summary"]["successful_agents"] == 1
    assert body["summary"]["retries"] == 1
    assert body["summary"]["tool_calls"] == 1
    assert len(body["events"]) == 8
    assert [e["timestamp_ns"] for e in body["events"]] == sorted(
        e["timestamp_ns"] for e in body["events"]
    )


def test_execution_events_do_not_store_raw_prompts_or_tool_outputs(client):
    run = "privacy-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    secret_quote = "The exact private ecological quotation"
    secret_coordinates = {"lat": 52.123456, "lon": -1.234567}

    event = observability.emit(
        run, "agent_completed", actor_type="agent", actor="claim_auditor",
        operation_id="agent-private", input_value={"quote": secret_quote},
        output_value={"coordinates": secret_coordinates}, status="success",
    )

    serialized = str(store.all_(run, "execution_event"))
    assert secret_quote not in serialized
    assert "52.123456" not in serialized
    assert event["input_sha256"]
    assert event["output_sha256"]
    assert event["input_shape"]["keys"] == ["quote"]
    assert event["output_shape"]["keys"] == ["coordinates"]


def test_execution_unknown_run_returns_404(client):
    response = client.get("/runs/not-a-run/execution")
    assert response.status_code == 404


def test_execution_limit_is_validated(client):
    run = "limit-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    assert client.get(f"/runs/{run}/execution?limit=0").status_code == 400
    assert client.get(f"/runs/{run}/execution?limit=5001").status_code == 400
