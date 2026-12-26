"""Deterministic provider failure, circuit-breaker and safe-degradation tests."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from demo import make_demo
from fieldproof import cli, config, observability, reliability, store, tools


@pytest.fixture()
def reliability_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(config, "AGENT_MIN_INTERVAL", 0)
    monkeypatch.setattr(config, "AGENT_RETRIES", 6)
    monkeypatch.setattr(config, "AGENT_CIRCUIT_FAILURE_THRESHOLD", 3)
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    make_demo.make("flawed", True, root=config.PROJECTS)
    return tmp_path


def _audit(scenario: str, decide=None):
    return asyncio.run(cli.audit(
        "flawed", offline=True, decide=decide,
        fault_injector=reliability.FaultInjector(scenario),
    ))


def _events(run_id: str):
    rows = list(store.all_(run_id, "execution_event").values())
    return sorted(rows, key=lambda row: row.get("timestamp_ns", 0))


def _agent_attempts(run_id: str, agent: str = "intake"):
    return [event for event in _events(run_id)
            if event.get("actor_type") == "agent"
            and event.get("actor") == agent
            and event.get("event_type") == "agent_attempt_started"]


def test_classifies_short_rate_limit_as_retryable():
    decision = reliability.classify_failure(
        "429 TOO_MANY_REQUESTS rate limit per minute; Retry-After: 8 seconds")
    assert decision.category == "rate_limited"
    assert decision.retryable is True
    assert decision.opens_circuit is False
    assert decision.retry_after_seconds == 8


def test_classifies_daily_quota_as_terminal():
    decision = reliability.classify_failure(
        "429 RESOURCE_EXHAUSTED: daily quota exceeded; requests per day exhausted")
    assert decision.category == "quota_exhausted"
    assert decision.retryable is False
    assert decision.opens_circuit is True


def test_classifies_billing_and_auth_as_terminal():
    billing = reliability.classify_failure("billing disabled for this project")
    auth = reliability.classify_failure("403 PERMISSION_DENIED invalid API key")
    assert billing.opens_circuit and not billing.retryable
    assert auth.opens_circuit and not auth.retryable


def test_malformed_output_does_not_open_or_inflate_provider_circuit():
    decision = reliability.classify_failure("1 validation error for IntakeOutput")
    assert decision.category == "invalid_output"
    assert decision.retryable is False
    assert decision.opens_circuit is False
    breaker = reliability.ProviderCircuitBreaker(failure_threshold=2)
    opened, snapshot = breaker.record_failure(decision)
    assert opened is False
    assert snapshot["state"] == "closed"
    assert snapshot["total_failures"] == 0


def test_transient_failures_open_circuit_at_threshold():
    breaker = reliability.ProviderCircuitBreaker(failure_threshold=3)
    transient = reliability.classify_failure("503 UNAVAILABLE")
    assert breaker.allow_call()
    opened, _ = breaker.record_failure(transient)
    assert not opened and breaker.allow_call()
    opened, _ = breaker.record_failure(transient)
    assert not opened and breaker.allow_call()
    opened, snapshot = breaker.record_failure(transient)
    assert opened
    assert snapshot["state"] == "open"
    assert not breaker.allow_call()


def test_success_resets_consecutive_transient_failure_counter():
    breaker = reliability.ProviderCircuitBreaker(failure_threshold=3)
    transient = reliability.classify_failure("503 UNAVAILABLE")
    breaker.record_failure(transient)
    breaker.record_failure(transient)
    snapshot = breaker.record_success()
    assert snapshot["consecutive_transient_failures"] == 0
    breaker.record_failure(transient)
    assert breaker.allow_call()


def test_terminal_error_opens_circuit_immediately():
    breaker = reliability.ProviderCircuitBreaker(failure_threshold=3)
    terminal = reliability.classify_failure("daily quota exceeded")
    opened, snapshot = breaker.record_failure(terminal)
    assert opened
    assert snapshot["state"] == "open"
    assert snapshot["reason_code"] == "daily_or_project_quota_exhausted"


def test_rate_limit_fault_recovers_on_second_attempt(reliability_sandbox):
    result = _audit("rate_limit_recovery")
    run_id = result["run_id"]
    assert len(_agent_attempts(run_id)) == 2
    assert any(e["event_type"] == "agent_retry" for e in _events(run_id))
    circuit = store.get(run_id, "meta", "provider_circuit")
    assert circuit["state"] == "closed"
    assert result["decision"] == "pending"


def test_service_unavailable_recovers_after_bounded_retries(reliability_sandbox):
    result = _audit("service_unavailable_recovery")
    run_id = result["run_id"]
    assert len(_agent_attempts(run_id)) == 3
    assert len([e for e in _events(run_id)
                if e["event_type"] == "agent_retry"]) >= 2
    assert store.get(run_id, "meta", "provider_circuit")["state"] == "closed"


def test_timeout_is_recorded_and_retried(reliability_sandbox):
    result = _audit("timeout_recovery")
    run_id = result["run_id"]
    attempts = _agent_attempts(run_id)
    assert len(attempts) == 2
    failures = [e for e in _events(run_id)
                if e["event_type"] == "agent_attempt_failed"
                and e.get("actor") == "intake"]
    assert failures[0]["error_code"] == "timeout"
    assert store.get(run_id, "meta", "provider_circuit")["state"] == "closed"


def test_malformed_output_is_not_retried_or_treated_as_provider_outage(reliability_sandbox):
    result = _audit("malformed_output")
    run_id = result["run_id"]
    assert len(_agent_attempts(run_id)) == 1
    err = store.get(run_id, "agent_error", "intake")
    assert err["failure_category"] == "invalid_output"
    assert store.get(run_id, "meta", "provider_circuit")["state"] == "closed"


def test_daily_quota_opens_circuit_but_deterministic_checks_continue(reliability_sandbox):
    result = _audit("daily_quota_exhausted")
    run_id = result["run_id"]
    circuit = store.get(run_id, "meta", "provider_circuit")
    assert circuit["state"] == "open"
    checks = store.all_(run_id, "check_status")
    check_statuses = {key: value for key, value in checks.items()
                      if key.endswith("_check")}
    assert len(check_statuses) >= 4
    assert all(value == "ran" for value in check_statuses.values())
    events = _events(run_id)
    assert any(e["event_type"] == "provider_circuit_open" for e in events)
    assert any(e["event_type"] == "agent_skipped" and
               e.get("details", {}).get("reason_code") == "provider_circuit_open"
               for e in events)
    quality = reliability.assess_run_quality(run_id, store)
    assert quality["execution_status"] == "partial"
    assert quality["agent_failure_count"] >= 1
    assert quality["agent_skipped_count"] >= 1
    # Deterministic findings still exist, and failed remediation has a safe
    # human-review fallback instead of being represented as completed.
    assert store.all_(run_id, "finding")
    assert all(action.get("status") == "proposed"
               for action in store.all_(run_id, "action").values())


def test_repeated_transient_failures_open_circuit(reliability_sandbox):
    result = _audit("repeated_transient_circuit_open")
    run_id = result["run_id"]
    assert len(_agent_attempts(run_id)) == 3
    assert store.get(run_id, "meta", "provider_circuit")["state"] == "open"
    assert any(e["event_type"] == "provider_circuit_open" for e in _events(run_id))


def test_degraded_run_cannot_be_approved(reliability_sandbox):
    result = _audit(
        "daily_quota_exhausted",
        decide=lambda _message: {
            "decision": "approve", "reviewer": "Synthetic Reliability Test",
            "acknowledge": True,
        },
    )
    run_id = result["run_id"]
    approval = store.get(run_id, "meta", "approval")
    assert approval["decision"] == "reject"
    assert "incomplete" in approval["note"].lower()
    assert result["execution_status"] == "partial"
    report_text = Path(result["report"]).read_text(encoding="utf-8")
    assert "INCOMPLETE EXECUTION" in report_text
    assert "SAFE DEGRADATION" in report_text


def test_observed_tool_records_tool_failure(reliability_sandbox):
    run_id = "tool-failure-run"
    store.put(run_id, "meta", "project", {"folder": "flawed"})

    class FakeToolContext:
        state = {"run_id": run_id}
        agent_name = "synthetic_agent"
        function_call_id = "fc-1"

        def get_invocation_context(self):
            return SimpleNamespace(
                invocation_id="inv-1",
                agent=SimpleNamespace(name="synthetic_agent"),
            )

    @tools.observed_tool
    def broken_tool(tool_context):
        raise RuntimeError("simulated read-only evidence tool failure")

    with pytest.raises(RuntimeError, match="simulated read-only"):
        broken_tool(tool_context=FakeToolContext())

    events = sorted(store.all_(run_id, "execution_event").values(),
                    key=lambda event: event["timestamp_ns"])
    assert [event["event_type"] for event in events] == [
        "tool_started", "tool_failed"]
    failed = events[-1]
    assert failed["actor"] == "broken_tool"
    assert failed["error_code"] == "RuntimeError"


def test_reliability_summary_includes_errors_and_attempt_metrics(reliability_sandbox):
    result = _audit("rate_limit_recovery")
    summary = reliability.reliability_summary(result["run_id"], store)
    assert summary["agent_attempts"] >= 2
    assert summary["agent_retry_count"] >= 1
    assert summary["provider_circuit"]["state"] == "closed"


def test_timeout_event_uses_stable_error_category():
    assert observability.classify_error(TimeoutError()) == "timeout"


def test_retry_after_values_are_non_negative_and_bounded():
    from fieldproof.workflow import _retry_after_seconds, _retry_delay

    class RetryHint:
        retry_after = -4

    assert _retry_after_seconds(RetryHint()) == 0
    assert _retry_delay(0, RetryHint()) == 0

    class LongRetryHint:
        retry_after = 900

    assert _retry_delay(0, LongRetryHint()) == 120


def test_malformed_output_does_not_count_as_provider_failure():
    breaker = reliability.ProviderCircuitBreaker(failure_threshold=1)
    decision = reliability.classify_failure("Pydantic ValidationError: malformed output")
    opened, snapshot = breaker.record_failure(decision)
    assert not opened
    assert snapshot["state"] == "closed"
    assert snapshot["consecutive_transient_failures"] == 0


def test_run_quality_complete_only_after_finished_without_degradation(
    reliability_sandbox,
):
    run_id = "reliability-quality-complete"
    store.put(run_id, "meta", "runtime", {"finished_at": "2026-12-26T12:00:00Z"})
    store.put(run_id, "meta", "provider_circuit", {"state": "closed"})
    result = reliability.assess_run_quality(run_id, store)
    assert result["execution_status"] == "complete"
    assert result["degraded"] is False


def test_incomplete_required_stage_makes_run_partial(reliability_sandbox):
    run_id = "reliability-quality-partial"
    store.put(run_id, "meta", "runtime", {"finished_at": "2026-12-26T12:00:00Z"})
    store.put(run_id, "meta", "provider_circuit", {"state": "closed"})
    store.put(run_id, "check_status", "claim_audit", "incomplete")
    result = reliability.assess_run_quality(run_id, store)
    assert result["execution_status"] == "partial"
    assert result["degraded"] is True
    assert "one_or_more_required_stages_incomplete" in result["degradation_reasons"]


@pytest.mark.parametrize("scenario", ["billing_failure", "authentication_failure"])
def test_terminal_account_failures_open_circuit_without_retries(
    reliability_sandbox, scenario
):
    result = _audit(scenario)
    run_id = result["run_id"]
    circuit = store.get(run_id, "meta", "provider_circuit")
    assert circuit["state"] == "open"
    assert len(_agent_attempts(run_id)) == 1
    assert any(event["event_type"] == "provider_circuit_open"
               for event in _events(run_id))
    assert reliability.assess_run_quality(run_id, store)["execution_status"] == "partial"


def test_classifies_compact_google_per_minute_quota_metric_as_retryable():
    message = (
        '429 RESOURCE_EXHAUSTED: Quota exceeded for quota metric '
        '"generativelanguage.googleapis.com/generate_content_requests" '
        'and limit "GenerateRequestsPerMinutePerProject"; '
        'retryDelay: "8s"'
    )
    decision = reliability.classify_failure(message)
    assert decision.category == "rate_limited"
    assert decision.retryable is True
    assert decision.opens_circuit is False
    assert decision.retry_after_seconds == 8


def test_classifies_compact_google_per_day_quota_metric_as_terminal():
    message = (
        '429 RESOURCE_EXHAUSTED: Quota exceeded for quota metric '
        '"generate_content_requests" and limit "GenerateRequestsPerDayPerProject"'
    )
    decision = reliability.classify_failure(message)
    assert decision.category == "quota_exhausted"
    assert decision.retryable is False
    assert decision.opens_circuit is True


def test_ambiguous_resource_exhausted_with_short_retry_delay_is_recoverable():
    decision = reliability.classify_failure(
        '429 RESOURCE_EXHAUSTED: quota exceeded; retryDelay: "32s"')
    assert decision.category == "rate_limited"
    assert decision.retryable is True



def test_reliability_summary_recomputes_degradation_while_run_is_active(
    reliability_sandbox,
):
    run_id = "reliability-live-circuit"
    store.put(run_id, "meta", "runtime", {"started_at": "2026-12-26T12:00:00Z"})
    store.put(run_id, "meta", "reliability", {
        "execution_status": "in_progress", "degraded": False,
        "degradation_reasons": [],
    })
    store.put(run_id, "meta", "provider_circuit", {
        "state": "open", "reason_code": "daily_or_project_quota_exhausted",
    })
    store.put(run_id, "agent_error", "intake", {
        "failure_category": "quota_exhausted",
    })
    result = reliability.reliability_summary(run_id, store)
    assert result["execution_status"] == "partial"
    assert result["degraded"] is True
    assert "provider_circuit_open" in result["degradation_reasons"]


def test_unexpected_workflow_stage_failure_marks_run_partial(reliability_sandbox):
    run_id = "reliability-unexpected-stage-failure"
    store.put(run_id, "meta", "runtime", {"finished_at": "2026-12-26T12:00:00Z"})
    store.put(run_id, "meta", "provider_circuit", {"state": "closed"})
    store.put(run_id, "execution_event", "stage-failure-event", {
        "event_type": "stage_failed", "actor_type": "stage",
        "actor": "ingestion",
    })
    store.put(run_id, "execution_event", "workflow-failure-event", {
        "event_type": "workflow_failed", "actor_type": "workflow",
    })
    result = reliability.assess_run_quality(run_id, store)
    assert result["execution_status"] == "partial"
    assert result["stage_failure_count"] == 1
    assert result["workflow_failure_count"] == 1
    assert "one_or_more_workflow_stages_failed" in result["degradation_reasons"]


def test_repeated_failure_injector_uses_configured_threshold():
    injector = reliability.FaultInjector(
        "repeated_transient_circuit_open", failure_threshold=2)
    with pytest.raises(reliability.InjectedFailure):
        injector.before_attempt("intake", 1)
    with pytest.raises(reliability.InjectedFailure):
        injector.before_attempt("intake", 2)
    # The third attempt should be allowed to reach the offline model.
    injector.before_attempt("intake", 3)


@pytest.mark.parametrize("message", [
    "503 UNAVAILABLE; Retry-After: 180 seconds",
    "429 TOO_MANY_REQUESTS rate limit; Retry-After: 180 seconds",
])
def test_long_provider_retry_after_opens_circuit_instead_of_retrying_early(message):
    decision = reliability.classify_failure(message)
    assert decision.retryable is False
    assert decision.opens_circuit is True
    assert decision.category == "retry_window_too_long"
