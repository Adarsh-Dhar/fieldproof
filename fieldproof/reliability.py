"""Provider failure classification, per-run circuit breaking and safe degradation.

This module contains deterministic policy only. It does not call providers, sleep,
or mutate audit findings. The workflow owns retry timing and emits the resulting
state transitions to the existing execution event stream.
"""
from __future__ import annotations

import asyncio
import re
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FailureDecision:
    category: str
    retryable: bool
    opens_circuit: bool = False
    retry_after_seconds: float | None = None
    reason_code: str = "non_retryable"


def _retry_after(error: BaseException | str | None) -> float | None:
    if error is None:
        return None
    for attr in ("retry_after", "retry_after_seconds"):
        value = getattr(error, attr, None)
        if isinstance(value, (int, float)) and value >= 0:
            return float(value)
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        try:
            value = float(raw)
            return value if value >= 0 else None
        except (TypeError, ValueError):
            pass
    text = str(error)
    match = re.search(
        r"retry[-_ ]?(?:after|in|delay)\D{0,24}(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)?",
        text, re.I)
    return float(match.group(1)) if match else None


def _status_code(error: BaseException | str | None) -> int | None:
    if error is None:
        return None
    for candidate in (getattr(error, "status_code", None),
                      getattr(error, "code", None),
                      getattr(getattr(error, "response", None), "status_code", None)):
        try:
            if candidate is not None and 100 <= int(candidate) <= 599:
                return int(candidate)
        except (TypeError, ValueError):
            continue
    match = re.search(r"\b(429|500|502|503|504)\b", str(error))
    return int(match.group(1)) if match else None


def classify_failure(error: BaseException | str | None) -> FailureDecision:
    """Classify provider/tool errors into a conservative retry decision.

    Daily quota, billing and authentication failures open the run circuit
    immediately. Short-window rate limits and transient transport failures are
    retryable. Invalid model output is not a provider-health failure and never
    opens the circuit.
    """
    text = str(error or "").lower()
    retry_after = _retry_after(error)
    status = _status_code(error)

    # Terminal account/project faults must not be retried or fan out to more
    # calls. Test these before broad 429/RESOURCE_EXHAUSTED matching.
    if any(token in text for token in (
        "billing", "payment required", "billing disabled", "billing not enabled",
        "insufficient funds", "account suspended", "project is not active",
    )):
        return FailureDecision("billing_failure", False, True, retry_after,
                               "billing_or_account_blocked")
    if status in (401, 403) or any(token in text for token in (
        "unauthorized", "unauthenticated", "permission_denied",
        "permission denied", "invalid api key", "api key not valid",
        "authentication failed", "access denied",
    )):
        return FailureDecision("authentication_failure", False, True,
                               retry_after, "provider_authentication_failed")

    compact = re.sub(r"[^a-z0-9]+", "", text)
    daily_quota = (
        any(token in text for token in (
            "daily quota", "quota per day", "per day quota", "requests per day",
            "tokens per day", "daily limit", "limit per day",
        ))
        or any(token in compact for token in (
            "requestsperday", "tokensperday", "generaterequestsperday",
            "generatecontentrequestsperday", "perdayquota",
        ))
    )
    per_minute = (
        any(token in text for token in (
            "per minute", "per-minute", "requests per minute", "tokens per minute",
            "rate limit", "too many requests", "requests/minute", "rpm limit",
        ))
        or any(token in compact for token in (
            "perminute", "requestsperminute", "tokensperminute",
            "generaterequestsperminute", "generatecontentrequestsperminute",
            "rpmperproject",
        ))
    )
    resource_exhausted = "resource_exhausted" in text or "resource exhausted" in text

    if daily_quota:
        return FailureDecision("quota_exhausted", False, True, retry_after,
                               "daily_or_project_quota_exhausted")

    if retry_after is not None and retry_after > 120 and (
        status == 429 or status in (500, 502, 503, 504)
    ):
        return FailureDecision("retry_window_too_long", False, True,
                               retry_after, "provider_retry_after_exceeds_safe_wait")

    # Google quota errors frequently encode windows in metric names such as
    # GenerateRequestsPerMinutePerProject, without spaces. Also, a short
    # retryDelay is evidence of a temporary quota window even when the message
    # omits the metric. Do not confuse these with explicit per-day limits.
    if per_minute or status == 429 and retry_after is not None and retry_after <= 120:
        if retry_after is None or retry_after <= 120:
            return FailureDecision("rate_limited", True, False, retry_after,
                                   "short_window_rate_limit")
        return FailureDecision("rate_limit_window_too_long", False, True,
                               retry_after, "long_rate_limit_window")
    if status == 429 and not (resource_exhausted or "quota" in text):
        return FailureDecision("rate_limited", True, False, retry_after,
                               "http_429_rate_limit")
    if resource_exhausted or "quota" in text:
        return FailureDecision("quota_exhausted", False, True, retry_after,
                               "quota_exhausted_or_window_unknown")

    if "agent returned no output" in text or "empty model response" in text:
        return FailureDecision("empty_response", True, False, retry_after,
                               "empty_provider_response")

    if isinstance(error, (asyncio.TimeoutError, TimeoutError)) or any(
        token in text for token in ("timeout", "timed out", "deadline exceeded")
    ):
        return FailureDecision("timeout", True, False, retry_after,
                               "provider_timeout")

    if status in (500, 502, 503, 504) or any(token in text for token in (
        "service unavailable", "temporarily unavailable", "overloaded",
        "server error", "connection reset", "connection aborted",
    )):
        return FailureDecision("provider_unavailable", True, False,
                               retry_after, "transient_provider_failure")

    if any(token in text for token in (
        "connection", "network", "socket", "temporarily disconnected",
    )):
        return FailureDecision("network_error", True, False, retry_after,
                               "transient_network_failure")

    if any(token in text for token in (
        "validationerror", "validation error", "malformed", "schema",
        "invalid output", "model output",
    )):
        return FailureDecision("invalid_output", False, False, retry_after,
                               "structured_output_invalid")

    return FailureDecision("unknown_failure", False, False, retry_after,
                           "unclassified_non_retryable_failure")


class ProviderCircuitBreaker:
    """Per-audit circuit breaker; once open it remains open for that run.

    A successful call resets the consecutive transient-failure counter. A
    terminal account/quota error opens immediately. Repeated transient errors
    open after `failure_threshold`. Already-running parallel calls are allowed
    to finish; no new provider calls are admitted after the open transition.
    """

    def __init__(self, failure_threshold: int = 3):
        self.failure_threshold = max(1, int(failure_threshold))
        self._lock = threading.RLock()
        self._state = "closed"
        self._consecutive_failures = 0
        self._total_failures = 0
        self._total_successes = 0
        self._opened_at = None
        self._reason_code = None
        self._category = None

    def allow_call(self) -> bool:
        with self._lock:
            return self._state == "closed"

    def record_success(self) -> dict:
        with self._lock:
            self._total_successes += 1
            self._consecutive_failures = 0
            return self.snapshot()

    def record_failure(self, decision: FailureDecision) -> tuple[bool, dict]:
        """Return (newly_opened, snapshot). Non-provider faults don't count."""
        with self._lock:
            if self._state == "open":
                return False, self.snapshot()
            # Invalid structured output and other non-provider faults remain
            # visible in the execution event log, but must not inflate the
            # provider-health failure counter or trip the provider circuit.
            if not (decision.opens_circuit or decision.retryable):
                return False, self.snapshot()
            self._total_failures += 1
            if decision.opens_circuit:
                self._open(decision.category, decision.reason_code)
                return True, self.snapshot()
            if decision.retryable:
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.failure_threshold:
                    self._open("repeated_transient_failures",
                               "transient_failure_threshold_reached")
                    return True, self.snapshot()
            return False, self.snapshot()

    def _open(self, category: str, reason_code: str) -> None:
        if self._state == "open":
            return
        self._state = "open"
        self._opened_at = time.time()
        self._category = category
        self._reason_code = reason_code

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "failure_threshold": self.failure_threshold,
                "consecutive_transient_failures": self._consecutive_failures,
                "total_failures": self._total_failures,
                "total_successes": self._total_successes,
                "opened_at": self._opened_at,
                "category": self._category,
                "reason_code": self._reason_code,
                "recovery_policy": "new_audit_required" if self._state == "open" else "closed",
            }


def assess_run_quality(run_id: str, store_module) -> dict:
    """Derive an honest run-quality status from persisted records."""
    errors = store_module.all_(run_id, "agent_error")
    failed_errors = {
        key: value for key, value in errors.items()
        if value.get("failure_category") != "provider_circuit_open"
    }
    statuses = store_module.all_(run_id, "check_status")
    circuit = store_module.get(run_id, "meta", "provider_circuit") or {
        "state": "closed", "reason_code": None,
    }
    execution_events = list(store_module.all_(run_id, "execution_event").values())
    tool_failure_count = sum(
        1 for event in execution_events
        if event.get("event_type") == "tool_failed"
    )
    agent_skipped_count = sum(
        1 for event in execution_events
        if event.get("event_type") == "agent_skipped"
    )
    stage_failure_count = sum(
        1 for event in execution_events
        if event.get("event_type") == "stage_failed"
    )
    workflow_failure_count = sum(
        1 for event in execution_events
        if event.get("event_type") == "workflow_failed"
    )
    incomplete_statuses = {
        key: value for key, value in statuses.items()
        if value in ("not_run", "incomplete", "partial", "failed")
    }
    reasons = []
    if failed_errors:
        reasons.append("one_or_more_agent_operations_failed")
    if tool_failure_count:
        reasons.append("one_or_more_evidence_tool_calls_failed")
    if incomplete_statuses:
        reasons.append("one_or_more_required_stages_incomplete")
    if stage_failure_count or workflow_failure_count:
        reasons.append("one_or_more_workflow_stages_failed")
    if circuit.get("state") == "open":
        reasons.append("provider_circuit_open")
    runtime = store_module.get(run_id, "meta", "runtime") or {}
    quality = "partial" if reasons else (
        "complete" if runtime.get("finished_at") else "in_progress")
    return {
        "execution_status": quality,
        "degraded": bool(reasons),
        "degradation_reasons": reasons,
        "agent_failure_count": len(failed_errors),
        "agent_skipped_count": agent_skipped_count,
        "tool_failure_count": tool_failure_count,
        "stage_failure_count": stage_failure_count,
        "workflow_failure_count": workflow_failure_count,
        "incomplete_stage_count": len(incomplete_statuses),
        "incomplete_stages": incomplete_statuses,
        "provider_circuit": circuit,
        "human_decision_required": True,
        "note": (
            "Some AI or required workflow stages did not complete. This run "
            "must not be treated as a successful or complete assessment."
            if reasons else
            ("Workflow stages completed; ecological conclusions still require human review."
             if quality == "complete" else
             "No terminal degradation is recorded so far; workflow is still in progress.")
        ),
    }


class InjectedFailure(RuntimeError):
    """Only used by the local Reliability Lab fault-injection harness."""


class FaultInjector:
    """Deterministic, local-only provider fault plans for repeatable tests.

    This object is passed only through the CLI/test workflow factory. The API
    never accepts a fault-injection parameter.
    """

    SCENARIOS = (
        "rate_limit_recovery",
        "service_unavailable_recovery",
        "timeout_recovery",
        "daily_quota_exhausted",
        "billing_failure",
        "authentication_failure",
        "repeated_transient_circuit_open",
        "malformed_output",
    )

    def __init__(self, scenario: str, failure_threshold: int = 3):
        if scenario not in self.SCENARIOS:
            raise ValueError(f"unsupported scenario: {scenario}")
        self.scenario = scenario
        self.failure_threshold = max(1, int(failure_threshold))

    def before_attempt(self, agent_name: str, attempt: int) -> None:
        if agent_name != "intake":
            return
        if self.scenario == "rate_limit_recovery" and attempt == 1:
            raise InjectedFailure(
                "429 TOO_MANY_REQUESTS rate limit per minute; Retry-After: 0.01 seconds")
        if self.scenario == "service_unavailable_recovery" and attempt <= 2:
            raise InjectedFailure(
                "503 UNAVAILABLE simulated transient provider error; Retry-After: 0.01 seconds")
        if self.scenario == "timeout_recovery" and attempt == 1:
            raise asyncio.TimeoutError("simulated provider timeout")
        if self.scenario == "daily_quota_exhausted" and attempt == 1:
            raise InjectedFailure(
                "429 RESOURCE_EXHAUSTED: daily quota exceeded; requests per day exhausted")
        if self.scenario == "billing_failure" and attempt == 1:
            raise InjectedFailure(
                "402 PAYMENT_REQUIRED: billing disabled for this project")
        if self.scenario == "authentication_failure" and attempt == 1:
            raise InjectedFailure(
                "403 PERMISSION_DENIED: invalid API key")
        if (self.scenario == "repeated_transient_circuit_open"
                and attempt <= self.failure_threshold):
            raise InjectedFailure(
                "503 UNAVAILABLE simulated repeated provider failure; Retry-After: 0.01 seconds")

    def after_attempt(self, agent_name: str, attempt: int, output: Any) -> Any:
        if (self.scenario == "malformed_output" and agent_name == "intake"
                and attempt == 1):
            return {"claims": "this-is-not-a-list"}
        return output


def reliability_summary(run_id: str, store_module) -> dict:
    """Compact metrics for UI/API/reporting, based on recorded execution events."""
    events = list(store_module.all_(run_id, "execution_event").values())
    circuit = store_module.get(run_id, "meta", "provider_circuit") or {
        "state": "closed", "reason_code": None,
    }
    categories: dict[str, int] = {}
    for event in events:
        code = event.get("error_code")
        if code:
            categories[code] = categories.get(code, 0) + 1
    attempts = sum(1 for event in events
                   if event.get("event_type") == "agent_attempt_started")
    retries = sum(1 for event in events
                  if event.get("event_type") in ("agent_retry", "tool_retry"))
    failed_attempts = sum(1 for event in events
                          if event.get("event_type") == "agent_attempt_failed")
    # Recompute on every read so an in-progress audit immediately reflects a
    # newly opened provider circuit, a terminal agent error or a failed tool.
    # The persisted final snapshot remains useful for reports, but it must not
    # mask failures that occur after the initial "running" record is written.
    quality = assess_run_quality(run_id, store_module)
    return {
        **quality,
        "provider_circuit": circuit,
        "agent_attempts": attempts,
        "agent_retry_count": retries,
        "agent_failed_attempts": failed_attempts,
        "error_categories": categories,
    }
