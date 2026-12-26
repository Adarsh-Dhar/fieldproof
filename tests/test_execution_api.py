"""Tests for privacy-conscious, run-scoped execution observability."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, observability, store, workflow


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


@pytest.fixture()
def store_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(api, "API_KEY", "")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)


def test_guardrail_intervention_is_recorded_per_rule(store_sandbox):
    run = "guard-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    claim = {"claim_id": "C-1", "type": "species_absence",
             "quote": "The site contains no bats."}

    verdict = workflow.guard(run, claim, {
        "verdict": "supported", "reasoning": "model says so",
        "evidence_for": [], "evidence_against": []})
    assert verdict["verdict"] == "cannot_assess"

    events = [e for e in store.all_(run, "execution_event").values()
              if e["event_type"] == "guardrail_intervention"]
    assert len(events) == 1
    assert events[0]["actor"] == "deterministic_guard"
    assert events[0]["details"]["reason_code"] == "absolute_absence_cap"
    assert events[0]["details"]["proposed_verdict"] == "supported"
    assert events[0]["details"]["verdict"] == "cannot_assess"


def test_unknown_evidence_citation_guardrail_is_recorded(store_sandbox):
    run = "guard-citation-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    claim = {"claim_id": "C-2", "type": "other", "quote": "A quote."}

    verdict = workflow.guard(run, claim, {
        "verdict": "supported", "reasoning": "model says so",
        "evidence_for": ["NOPE-1"], "evidence_against": []})
    assert verdict["verdict"] == "cannot_assess"

    events = [e for e in store.all_(run, "execution_event").values()
              if e["event_type"] == "guardrail_intervention"]
    assert [e["details"]["reason_code"] for e in events] == [
        "unknown_evidence_citations"]


def test_unexpected_stage_exception_records_stage_and_workflow_failure(store_sandbox):
    run = "stage-fail-run"
    store.put(run, "meta", "project", {"folder": "demo"})

    @workflow._guard_stage
    def boom():
        workflow._begin_stage(run, "intake")
        raise RuntimeError("unexpected boom")

    with pytest.raises(RuntimeError):
        boom()

    events = list(store.all_(run, "execution_event").values())
    types = [e["event_type"] for e in events]
    assert "stage_started" in types
    assert "stage_failed" in types
    assert "workflow_failed" in types
    failed = next(e for e in events if e["event_type"] == "stage_failed")
    assert failed["status"] == "failed"
    assert failed["error_code"] == "RuntimeError"


def test_stage_guard_ignores_already_terminal_stage(store_sandbox):
    run = "stage-terminal-run"
    store.put(run, "meta", "project", {"folder": "demo"})

    @workflow._guard_stage
    def completes_then_raises():
        op = workflow._begin_stage(run, "intake")
        observability.emit(run, "stage_completed", actor_type="stage",
                           actor="intake", operation_id=op, status="success")
        raise RuntimeError("late boom")

    with pytest.raises(RuntimeError):
        completes_then_raises()

    events = list(store.all_(run, "execution_event").values())
    stage_events = [e for e in events
                    if e.get("actor_type") == "stage"
                    and e["event_type"].startswith("stage_")]
    assert [e["event_type"] for e in stage_events] == [
        "stage_started", "stage_completed"]
    assert any(e["event_type"] == "workflow_failed" for e in events)


def test_active_agent_operation_links_tools_to_running_agent(store_sandbox):
    run = "parent-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    observability.emit(run, "agent_started", actor_type="agent",
                       actor="claim_auditor", operation_id="op-a1")
    observability.emit(run, "agent_completed", actor_type="agent",
                       actor="claim_auditor", operation_id="op-a1",
                       status="success")
    observability.emit(run, "agent_started", actor_type="agent",
                       actor="reviewer", operation_id="op-a2")

    assert observability.active_agent_operation(run, "reviewer") == "op-a2"
    assert observability.active_agent_operation(run, "claim_auditor") is None
    assert observability.active_agent_operation(run, "unknown") is None
    assert observability.active_agent_operation("", "reviewer") is None


def test_human_review_actions_emit_execution_events(store_sandbox):
    run = "human-run"
    store.put(run, "meta", "project", {"folder": "demo"})
    store.put(run, "meta", "evidence_manifest",
              {"manifest_sha256": "manifest-1"})
    store.put(run, "finding", "F-1", {
        "id": "F-1", "node": "timing", "rule": "NBW-WALK-START",
        "subject": "SV-1", "severity": "high", "status": "failed",
        "message": "issue", "evidence": []})
    store.put(run, "action", "F-1", {
        "finding_id": "F-1", "type": "additional_survey",
        "priority": "high", "description": "Run a follow-up survey.",
        "closing_test": "timing check passes", "status": "proposed"})
    store.put(run, "evidence", "EV-1", {"kind": "evidence"})
    store.put("human-run-next", "meta", "project", {"folder": "demo"})
    store.put("human-run-next", "evidence", "EV-9", {"kind": "evidence"})

    client = TestClient(api.app)
    reviewer = {"reviewer": "Sam Ecologist"}

    r = client.post(f"/runs/{run}/finding-reviews", json={
        "finding_id": "F-1", "decision": "confirm",
        "rationale": "checked against the survey records",
        "acknowledge": True, **reviewer})
    assert r.status_code == 200, r.text

    r = client.post(f"/runs/{run}/evidence-requests", json={
        "finding_id": "F-1", "request_type": "supply_documentation",
        "description": "Please supply the calibration certificate.",
        **reviewer})
    assert r.status_code == 200, r.text
    req_id = r.json()["request"]["id"]

    r = client.post(f"/runs/{run}/evidence-requests/{req_id}/fulfill", json={
        "submission_run_id": "human-run-next", "evidence_ids": ["EV-9"],
        "note": "certificate uploaded with re-audit", **reviewer})
    assert r.status_code == 200, r.text

    r = client.post(f"/runs/{run}/actions/F-1/status", json={
        "status": "in_progress",
        "note": "Site team fitted the replacement detector bracket.",
        "acknowledge": True, **reviewer})
    assert r.status_code == 200, r.text

    body = client.get(f"/runs/{run}/execution").json()
    events = {e["event_type"]: e for e in body["events"]
              if e["actor_type"] == "human"}
    assert {"human_finding_decision", "human_evidence_requested",
            "human_evidence_request_fulfilled",
            "human_remediation_progress"} <= set(events)
    assert events["human_finding_decision"]["status"] == "confirm"
    assert events["human_finding_decision"]["details"]["finding_id"] == "F-1"
    assert events["human_evidence_requested"]["details"]["request_id"] == req_id
    assert events["human_evidence_request_fulfilled"]["status"] == "fulfilled"
    assert events["human_remediation_progress"]["status"] == "in_progress"
