"""Privacy-conscious, append-only execution observability for one audit run.

The event stream deliberately stores hashes and structural summaries rather than
raw agent prompts, source text, tool results, or coordinates. Audit evidence
continues to live in the existing evidence snapshot and document store.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from . import store


SAFE_DETAIL_KEYS = {
    "mode", "attempt", "max_attempts", "retryable", "retry_after_seconds",
    "delay_seconds", "error_code", "status", "claim_id", "verdict",
    "evidence_ids", "evidence_count", "finding_count", "record_count",
    "source_stage", "target_stage", "reason_code", "check", "tool_name",
    "output_schema", "result_count", "round", "accepted",
    "invocation_id", "function_call_id", "agent_name", "actor_id", "actor_role", "tool_count",
    "claim_count", "page_count", "duration_ms", "files_count",
    "proposed_verdict", "guardrail_rule",
    "finding_id", "request_id", "decision", "request_type", "submission_run_id",
    "failure_count", "consecutive_failures", "failure_threshold",
    "circuit_state", "execution_status", "degraded", "agent_failure_count",
    "incomplete_stage_count", "error_code", "retryable", "tool_failure_count",
}


def _now() -> tuple[str, int]:
    ns = time.time_ns()
    return datetime.fromtimestamp(ns / 1_000_000_000, timezone.utc).isoformat(), ns


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, default=str).encode("utf-8")
    except Exception:
        return repr(type(value).__name__).encode("utf-8")


def _digest(value: Any) -> str | None:
    if value is None:
        return None
    return hashlib.sha256(_canonical(value)).hexdigest()


def _shape(value: Any) -> dict | None:
    """Return counts and key names only; never return values from model/tool data."""
    if value is None:
        return None
    if isinstance(value, dict):
        counts = {
            str(key): len(item)
            for key, item in value.items()
            if isinstance(item, (list, dict))
        }
        return {
            "type": "object",
            "key_count": len(value),
            "keys": sorted(str(key) for key in value.keys())[:40],
            "collection_counts": counts,
        }
    if isinstance(value, (list, tuple, set)):
        return {"type": "array", "count": len(value)}
    return {"type": type(value).__name__}


def _safe_details(details: dict | None) -> dict:
    safe: dict[str, Any] = {}
    for key, value in (details or {}).items():
        if key not in SAFE_DETAIL_KEYS:
            continue
        if isinstance(value, bool) or value is None:
            safe[key] = value
        elif isinstance(value, (int, float)):
            safe[key] = value
        elif isinstance(value, str):
            safe[key] = value[:120]
        elif key == "evidence_ids" and isinstance(value, (list, tuple)):
            safe[key] = [str(item)[:80] for item in value[:50]]
        elif isinstance(value, (list, tuple)):
            safe[key] = [str(item)[:80] for item in value[:20]]
    return safe


def classify_error(error: BaseException | str | None) -> str | None:
    if error is None:
        return None
    if isinstance(error, (TimeoutError,)):
        return "timeout"
    text = str(error).lower()
    if any(word in text for word in ("billing", "payment required", "account suspended")):
        return "billing_failure"
    if "quota" in text or "resource_exhausted" in text:
        return "quota_exhausted"
    if "429" in text or "rate limit" in text:
        return "rate_limited"
    if any(code in text for code in ("503", "502", "500", "504", "unavailable", "overloaded")):
        return "provider_unavailable"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if any(word in text for word in ("unauthorized", "unauthenticated", "permission_denied", "invalid api key")):
        return "authentication_or_permission"
    if any(word in text for word in ("validation", "malformed", "schema")):
        return "invalid_output"
    if any(word in text for word in ("connection", "network", "socket")):
        return "network_error"
    return type(error).__name__ if isinstance(error, BaseException) else "unknown"


def emit(
    run_id: str,
    event_type: str,
    *,
    actor_type: str = "workflow",
    actor: str = "orchestrator",
    operation_id: str | None = None,
    parent_operation_id: str | None = None,
    status: str | None = None,
    attempt: int | None = None,
    duration_ms: int | None = None,
    input_value: Any = None,
    output_value: Any = None,
    error: BaseException | str | None = None,
    retryable: bool | None = None,
    details: dict | None = None,
) -> dict | None:
    """Append one safe event. The event ID is time-sortable and collision-resistant."""
    if not run_id:
        return None
    timestamp, timestamp_ns = _now()
    event_id = f"{timestamp_ns:020d}-{uuid.uuid4().hex}"
    record = {
        "event_id": event_id,
        "timestamp": timestamp,
        "timestamp_ns": timestamp_ns,
        "event_type": event_type,
        "actor_type": actor_type,
        "actor": actor,
        "operation_id": operation_id,
        "parent_operation_id": parent_operation_id,
        "status": status,
        "attempt": attempt,
        "duration_ms": duration_ms,
        "input_sha256": _digest(input_value),
        "input_shape": _shape(input_value),
        "output_sha256": _digest(output_value),
        "output_shape": _shape(output_value),
        "error_type": type(error).__name__ if isinstance(error, BaseException) else None,
        "error_code": classify_error(error),
        "retryable": retryable,
        "details": _safe_details(details),
    }
    store.put(run_id, "execution_event", event_id, record)
    return record


def _aggregate(events: list[dict], actor_type: str, start_name: str,
               success_name: str, failure_name: str, prefix: str) -> list[dict]:
    grouped: dict[str, dict] = {}
    for event in events:
        if event.get("actor_type") != actor_type:
            continue
        op_id = event.get("operation_id")
        if not op_id:
            continue
        item = grouped.setdefault(op_id, {
            "operation_id": op_id,
            "name": event.get("actor"),
            "status": "running",
            "started_at": None,
            "finished_at": None,
            "duration_ms": None,
            "attempts": 0,
            "retries": 0,
            "failures": 0,
            "parent_operation_id": event.get("parent_operation_id"),
            "error_code": None,
            "result_shape": None,
        })
        kind = event.get("event_type")
        if kind == start_name:
            item["started_at"] = event.get("timestamp")
            item["status"] = event.get("status") or "running"
        elif kind.endswith("attempt_started"):
            item["attempts"] += 1
        elif kind.endswith("retry"):
            item["retries"] += 1
        elif kind.endswith("attempt_failed"):
            item["failures"] += 1
            item["error_code"] = event.get("error_code")
        elif kind == success_name:
            item["status"] = event.get("status") or "success"
            item["finished_at"] = event.get("timestamp")
            item["duration_ms"] = event.get("duration_ms")
            item["result_shape"] = event.get("output_shape")
        elif kind == failure_name:
            item["status"] = "failed"
            item["finished_at"] = event.get("timestamp")
            item["duration_ms"] = event.get("duration_ms")
            item["error_code"] = event.get("error_code")
            item["failures"] = max(1, item["failures"])
        elif kind == f"{prefix}_skipped":
            item["status"] = "skipped"
            item["finished_at"] = event.get("timestamp")
        elif kind == f"{prefix}_cancelled":
            item["status"] = "cancelled"
            item["finished_at"] = event.get("timestamp")
            item["duration_ms"] = event.get("duration_ms")
        elif kind == f"{prefix}_completed":
            item["status"] = event.get("status") or "success"
            item["finished_at"] = event.get("timestamp")
            item["duration_ms"] = event.get("duration_ms")
    return sorted(grouped.values(), key=lambda x: x.get("started_at") or "")


def active_agent_operation(run_id: str, agent_name: str | None) -> str | None:
    """Return the most recent unfinished operation for an agent, if any.

    ADK tool contexts expose the active agent name on supported versions. The
    workflow currently invokes each same-named specialist sequentially, so the
    latest unfinished operation is a safe parent for its tool calls.
    """
    if not run_id or not agent_name:
        return None
    events = list(store.all_(run_id, "execution_event").values())
    events.sort(key=lambda item: item.get("timestamp_ns", 0), reverse=True)
    terminal_operations = {
        item.get("operation_id") for item in events
        if item.get("event_type") in ("agent_completed", "agent_failed",
                                      "agent_cancelled")
    }
    for event in events:
        if event.get("actor_type") != "agent" or event.get("actor") != agent_name:
            continue
        if event.get("event_type") != "agent_started":
            continue
        operation_id = event.get("operation_id")
        if not operation_id:
            continue
        if operation_id not in terminal_operations:
            return operation_id
    return None


def execution_payload(run_id: str, *, limit: int = 5000) -> dict:
    """Read-only execution trace and aggregate views for one internal run ID."""
    rows = list(store.all_(run_id, "execution_event").values())
    rows.sort(key=lambda item: (item.get("timestamp_ns", 0), item.get("event_id", "")))
    truncated = len(rows) > limit
    events = rows[:limit]
    # Aggregates cover the complete run even when the returned event page is
    # capped. `truncated` tells the UI that the timeline is a partial view.
    agents = _aggregate(rows, "agent", "agent_started", "agent_completed",
                        "agent_failed", "agent")
    tools = _aggregate(rows, "tool", "tool_started", "tool_completed",
                       "tool_failed", "tool")
    stages = _aggregate(rows, "stage", "stage_started", "stage_completed",
                        "stage_failed", "stage")
    retries = sum(1 for e in rows if e.get("event_type") in
                  ("agent_retry", "tool_retry"))
    handoffs = sum(1 for e in rows if e.get("event_type") == "handoff")
    summary = {
        "event_count": len(rows),
        "agent_operations": len(agents),
        "agent_attempts": sum(a["attempts"] for a in agents),
        "successful_agents": sum(a["status"] == "success" for a in agents),
        "failed_agents": sum(a["status"] == "failed" for a in agents),
        "cancelled_agents": sum(a["status"] == "cancelled" for a in agents),
        "running_agents": sum(a["status"] == "running" for a in agents),
        "skipped_agents": sum(a["status"] == "skipped" for a in agents),
        "tool_calls": len(tools),
        "failed_tool_calls": sum(t["status"] == "failed" for t in tools),
        "retries": retries,
        "handoffs": handoffs,
        "stage_failures": sum(s["status"] == "failed" for s in stages),
        "cancelled_stages": sum(s["status"] == "cancelled" for s in stages),
        "agent_duration_ms": sum(a.get("duration_ms") or 0 for a in agents),
        "tool_duration_ms": sum(t.get("duration_ms") or 0 for t in tools),
    }
    runtime = store.get(run_id, "meta", "runtime") or {}
    from . import reliability
    reliability_data = reliability.reliability_summary(run_id, store)
    return {
        "run_id": run_id,
        "mode": runtime.get("mode") or (
            "offline" if store.get(run_id, "meta", "offline") else "live"
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "agents": agents,
        "tools": tools,
        "stages": stages,
        "reliability": reliability_data,
        "events": events,
        "truncated": truncated,
    }
