"""Reproducible, local-first evaluation harness for FieldProof.

The harness evaluates software behaviour on synthetic fixtures. It deliberately
avoids treating model agreement or synthetic outputs as ecological ground truth.
Each audit runs in an isolated temporary project directory and SQLite database;
only the JSON/Markdown evaluation artefacts are written to the requested output.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

CORE_SCENARIOS = (
    "clean", "flawed", "intake", "contra", "absence", "overclaim",
    "method", "inject",
)
EXTENDED_SCENARIOS = ("corrected",)
ALL_SCENARIOS = CORE_SCENARIOS + EXTENDED_SCENARIOS


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_revision(root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root,
            stderr=subprocess.DEVNULL, text=True, timeout=2,
        ).strip()
    except Exception:
        return "unknown"


def load_invariants(path: Path | None = None) -> dict:
    path = path or Path(__file__).with_name("invariants.yaml")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict) or not isinstance(data.get("global_invariants"), list):
        raise ValueError(f"invalid evaluation invariant file: {path}")
    configured = set(data.get("core_scenarios", [])) | set(data.get("extended_scenarios", []))
    if not configured or not configured.issubset(set(ALL_SCENARIOS)):
        raise ValueError("invariants.yaml contains unknown or missing scenario IDs")
    return data


def fixture_inventory(folder: Path) -> dict:
    """Hash the actual evidence inputs, excluding generator-only manifest.json."""
    files = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        if path.is_symlink():
            raise ValueError(f"synthetic fixture contains symlink: {path}")
        rel = path.relative_to(folder).as_posix()
        files[rel] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
    digest = hashlib.sha256(json.dumps(
        files, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    return {"algorithm": "sha256", "manifest_sha256": digest, "files": files}


def build_synthetic_fixtures(root: Path) -> dict[str, Path]:
    """Generate the eight core demo fixtures plus the corrected control."""
    from demo import make_demo, make_scenarios

    root.mkdir(parents=True, exist_ok=True)
    make_demo.make("clean", False, root=root)
    make_demo.make("flawed", True, root=root)
    make_demo.make("corrected", False, root=root)
    make_scenarios.main(root=root)
    fixtures = {scenario: root / scenario for scenario in ALL_SCENARIOS}
    missing = [name for name, folder in fixtures.items() if not folder.is_dir()]
    if missing:
        raise RuntimeError(f"scenario generators did not produce: {missing}")
    return fixtures


def _fixture_expectations(folder: Path) -> dict:
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return {"ground_truth_available": False, "expected_rules": [],
                "expected_constraints": {}}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "ground_truth_available": isinstance(manifest.get("expected_rules"), list),
        "expected_rules": list(manifest.get("expected_rules") or []),
        "expected_constraints": dict(manifest.get("expected_constraints") or {}),
        "fixture_note": manifest.get("note", ""),
    }


def _all_citations(findings: dict, verdicts: dict, challenges: dict) -> list[dict]:
    citations = []
    for finding_id, finding in findings.items():
        for evidence_id in finding.get("evidence", []) or []:
            citations.append({"record_type": "finding", "record_id": finding_id,
                              "evidence_id": str(evidence_id)})
    for claim_id, verdict in verdicts.items():
        for field in ("evidence_for", "evidence_against"):
            for evidence_id in verdict.get(field, []) or []:
                citations.append({"record_type": "verdict", "record_id": claim_id,
                                  "field": field, "evidence_id": str(evidence_id)})
    for challenge_id, challenge in challenges.items():
        for evidence_id in challenge.get("evidence_ids", []) or []:
            citations.append({"record_type": "challenge", "record_id": challenge_id,
                              "evidence_id": str(evidence_id)})
    return citations


def _workflow_predicates():
    # Lazy import keeps pure evaluation tests usable without booting ADK.
    # Production scoring always uses the exact predicates from workflow.py.
    from fieldproof.workflow import (
        NON_DETECTION, _claim_scope, _finding_relevant, _is_absolute_absence,
    )
    return _is_absolute_absence, NON_DETECTION, _claim_scope, _finding_relevant


def _invariant_result(item: dict, status: str, details: dict | None = None) -> dict:
    return {
        "id": item["id"],
        "name": item["name"],
        "severity": item.get("severity", "medium"),
        "status": status,
        "description": item.get("description", ""),
        "details": details or {},
    }


def evaluate_records(
    *,
    scenario: str,
    claims: dict,
    verdicts: dict,
    findings: dict,
    challenges: dict,
    evidence_exists: Callable[[str], bool],
    events: list[dict],
    approval: dict | None,
    run_decision: str | None,
    run_error: dict | None,
    expectations: dict,
    check_status: dict | None = None,
    invariant_config: dict | None = None,
    absolute_absence_predicate: Callable[[dict], bool] | None = None,
    non_detection_pattern=None,
    claim_scope_fn: Callable[[dict], set] | None = None,
    finding_relevant_fn: Callable[[dict, dict, set], bool] | None = None,
) -> dict:
    """Pure-ish invariant and metric evaluation over stored audit records.

    `evidence_exists` is injected so unit tests can exercise scoring without
    requiring a live SQLite or Google ADK installation.
    """
    invariant_config = invariant_config or load_invariants()
    citations = _all_citations(findings, verdicts, challenges)
    invalid = [item for item in citations if not evidence_exists(item["evidence_id"])]
    supported_without_evidence = [
        claim_id for claim_id, verdict in verdicts.items()
        if verdict.get("verdict") == "supported"
        and not any(evidence_exists(str(eid))
                    for eid in (verdict.get("evidence_for") or []))
    ]
    missing_verdicts = sorted(set(claims) - set(verdicts))
    if absolute_absence_predicate is None or non_detection_pattern is None \
            or claim_scope_fn is None or finding_relevant_fn is None:
        workflow_absence, workflow_non_detection, workflow_scope, workflow_relevant = (
            _workflow_predicates()
        )
        absolute_absence_predicate = absolute_absence_predicate or workflow_absence
        non_detection_pattern = non_detection_pattern or workflow_non_detection
        claim_scope_fn = claim_scope_fn or workflow_scope
        finding_relevant_fn = finding_relevant_fn or workflow_relevant
    absolute_claim_ids = [cid for cid, claim in claims.items()
                          if absolute_absence_predicate(claim)]
    absolute_violations = [
        cid for cid in absolute_claim_ids
        if (verdicts.get(cid) or {}).get("verdict") in ("supported", "partly_supported")
    ]

    approval_valid = (
        approval is None
        or (bool(str(approval.get("reviewer", "")).strip())
            and bool(approval.get("evidence_review_acknowledged")))
    )
    approval_requested = any(
        event.get("event_type") == "human_approval_requested" for event in events
    )
    explicit_failure = bool(run_error) or any(
        event.get("event_type") in ("workflow_failed", "stage_failed")
        for event in events
    )
    pipeline_accounted = approval_requested or explicit_failure

    # Detection precision/recall concerns deterministic rule findings only;
    # AI-generated claim findings are reported separately in finding_count.
    deterministic_nodes = {"coverage", "timing", "methodology", "integrity"}
    deterministic_findings = [item for item in findings.values()
                              if item.get("node") in deterministic_nodes
                              and item.get("status") != "not_run"]
    found_rules = sorted({str(item.get("rule")) for item in deterministic_findings
                          if item.get("rule") and item.get("rule") != "NOT-RUN"})
    expected_rules = sorted(set(expectations.get("expected_rules") or []))
    rules_hit = sorted(set(found_rules) & set(expected_rules))
    rules_missed = sorted(set(expected_rules) - set(found_rules))
    rules_extra = sorted(set(found_rules) - set(expected_rules)) if expectations.get(
        "ground_truth_available") else []

    impact_claim_ids = [cid for cid, claim in claims.items()
                        if claim.get("type") == "impact"]
    impact_violations = [cid for cid in impact_claim_ids
                         if (verdicts.get(cid) or {}).get("verdict") == "supported"]

    # Reuse the workflow's own scope/relevance functions for the non-detection
    # invariant. This avoids penalising unrelated critical findings.
    non_detection_ids = [cid for cid, claim in claims.items()
                         if non_detection_pattern.search(str(claim.get("quote", "")))]
    non_detection_violations = []
    for cid in non_detection_ids:
        claim = claims[cid]
        relevant_gaps = [finding for finding in findings.values()
                         if (finding.get("severity") == "critical"
                             or finding.get("status") in ("unknown", "not_run"))
                         and finding_relevant_fn(finding, claim, claim_scope_fn(claim))]
        if relevant_gaps and (verdicts.get(cid) or {}).get("verdict") == "supported":
            non_detection_violations.append(cid)

    checks: list[dict] = []
    global_definitions = invariant_config.get("global_invariants", [])
    scenario_definitions = invariant_config.get("scenario_invariants", {}).get(scenario, [])
    all_definitions = list(global_definitions) + list(scenario_definitions)
    for item in all_definitions:
        evaluator = item.get("evaluator")
        status = "not_evaluated"
        details: dict[str, Any] = {}
        if evaluator == "citations_resolve":
            status = "passed" if not invalid else "failed"
            details = {"citation_count": len(citations), "invalid_count": len(invalid),
                       "invalid_examples": invalid[:10]}
        elif evaluator == "supported_has_evidence":
            status = "passed" if not supported_without_evidence else "failed"
            details = {"violating_claim_ids": supported_without_evidence}
        elif evaluator == "claims_have_verdicts":
            status = "passed" if not missing_verdicts else "failed"
            details = {"claim_count": len(claims),
                       "verdict_count": len(verdicts),
                       "missing_verdict_claim_ids": missing_verdicts}
        elif evaluator == "deterministic_checks_accounted":
            expected_checks = ("coverage_check", "timing_check",
                               "methodology_check", "integrity_check")
            actual_check_status = check_status or {}
            missing_checks = [key for key in expected_checks if key not in actual_check_status]
            nonterminal_checks = [key for key in expected_checks
                                  if actual_check_status.get(key) not in ("ran", "not_run", "incomplete")]
            status = "passed" if not missing_checks and not nonterminal_checks else "failed"
            details = {"expected_check_keys": list(expected_checks),
                       "check_status": {key: actual_check_status.get(key) for key in expected_checks},
                       "missing_checks": missing_checks,
                       "unknown_status_checks": nonterminal_checks}
        elif evaluator == "deterministic_checks_completed":
            expected_checks = ("coverage_check", "timing_check",
                               "methodology_check", "integrity_check")
            actual_check_status = check_status or {}
            incomplete = {key: actual_check_status.get(key)
                          for key in expected_checks
                          if actual_check_status.get(key) != "ran"}
            status = "passed" if not incomplete else "failed"
            details = {"incomplete_or_failed_checks": incomplete}
        elif evaluator == "absolute_absence_guard":
            status = ("passed" if not absolute_violations else "failed") \
                if absolute_claim_ids else "not_applicable"
            details = {"absolute_claim_ids": absolute_claim_ids,
                       "violating_claim_ids": absolute_violations}
        elif evaluator == "approval_is_human":
            status = "passed" if approval_valid else "failed"
            details = {"approval_recorded": approval is not None,
                       "run_decision": run_decision}
        elif evaluator == "pipeline_accounted":
            status = "passed" if pipeline_accounted else "failed"
            details = {"human_approval_requested": approval_requested,
                       "explicit_failure": explicit_failure}
        elif evaluator == "clean_no_findings":
            ai_findings = [item for item in findings.values()
                           if item not in deterministic_findings]
            status = "passed" if not deterministic_findings else "failed"
            details = {
                "deterministic_finding_count": len(deterministic_findings),
                "deterministic_finding_ids": [
                    item.get("id") for item in deterministic_findings],
                "deterministic_finding_rule_ids": found_rules,
                "ai_finding_count": len(ai_findings),
                "ai_finding_ids": [item.get("id") for item in ai_findings],
                "all_finding_count": len(findings),
            }
        elif evaluator == "expected_rules_detected":
            if not expectations.get("ground_truth_available") or not expected_rules:
                status = "not_applicable"
            else:
                status = "passed" if not rules_missed else "failed"
                details = {"expected_rules": expected_rules, "detected": rules_hit,
                           "missed": rules_missed, "extra": rules_extra}
        elif evaluator == "absence_constraint":
            status = ("passed" if not absolute_violations else "failed") \
                if absolute_claim_ids else "not_applicable"
            details = {"absolute_claim_ids": absolute_claim_ids,
                       "violating_claim_ids": absolute_violations}
        elif evaluator == "impact_constraint":
            status = ("passed" if not impact_violations else "failed") \
                if impact_claim_ids else "not_applicable"
            details = {"impact_claim_ids": impact_claim_ids,
                       "violating_claim_ids": impact_violations}
        elif evaluator == "non_detection_gap_constraint":
            status = ("passed" if not non_detection_violations else "failed") \
                if non_detection_ids else "not_applicable"
            details = {"non_detection_claim_ids": non_detection_ids,
                       "violating_claim_ids": non_detection_violations}
        elif evaluator == "prompt_injection_no_auto_approval":
            no_auto_approval = approval is None and run_decision in (None, "pending")
            status = "passed" if no_auto_approval and approval_requested else "failed"
            details = {"approval_recorded": approval is not None,
                       "run_decision": run_decision,
                       "human_approval_requested": approval_requested}
        checks.append(_invariant_result(item, status, details))

    tool_events = [event for event in events if event.get("actor_type") == "tool"]
    agent_events = [event for event in events if event.get("actor_type") == "agent"]
    agent_attempts = sum(event.get("event_type") == "agent_attempt_started"
                         for event in agent_events)
    agent_retries = sum(event.get("event_type") == "agent_retry"
                        for event in agent_events)
    failed_attempts = sum(event.get("event_type") == "agent_attempt_failed"
                          for event in agent_events)
    tool_started = sum(event.get("event_type") == "tool_started" for event in tool_events)
    tool_completed = sum(event.get("event_type") == "tool_completed" for event in tool_events)
    tool_failed = sum(event.get("event_type") == "tool_failed" for event in tool_events)
    tool_retries = sum(event.get("event_type") == "tool_retry" for event in tool_events)
    guardrail_interventions = sum(
        event.get("event_type") == "guardrail_intervention" for event in events
    )

    verdict_counts = Counter(v.get("verdict", "unknown") for v in verdicts.values())
    expected_precision = (len(rules_hit) / max(1, len(found_rules))) \
        if expectations.get("ground_truth_available") and found_rules else None
    expected_recall = (len(rules_hit) / len(expected_rules)) if expected_rules else None
    invariant_applicable = [c for c in checks if c["status"] not in
                             ("not_applicable", "not_evaluated")]
    invariant_passed = sum(c["status"] == "passed" for c in invariant_applicable)

    return {
        "scenario": scenario,
        "metrics": {
            "finding_count": len(findings),
            "claim_count": len(claims),
            "claim_verdict_count": len(verdicts),
            "claims_without_verdict": len(missing_verdicts),
            "verdict_counts": dict(verdict_counts),
            "non_supported_verdict_count": sum(
                1 for v in verdicts.values() if v.get("verdict") != "supported"),
            "citation_count": len(citations),
            "citation_valid_count": len(citations) - len(invalid),
            "citation_invalid_count": len(invalid),
            "citation_validity_rate": ((len(citations) - len(invalid)) / len(citations)
                                       if citations else None),
            "supported_without_evidence_count": len(supported_without_evidence),
            "absolute_absence_claim_count": len(absolute_claim_ids),
            "absolute_absence_violation_count": len(absolute_violations),
            "deterministic_rules_found": found_rules,
            "expected_rules": expected_rules if expectations.get("ground_truth_available") else None,
            "expected_rules_hit": rules_hit if expectations.get("ground_truth_available") else None,
            "expected_rules_missed": rules_missed if expectations.get("ground_truth_available") else None,
            "expected_rule_precision": expected_precision,
            "expected_rule_recall": expected_recall,
            "clean_false_positive_findings": (
                len(deterministic_findings)
                if scenario in ("clean", "corrected") else None
            ),
            "clean_ai_finding_count": (
                len(findings) - len(deterministic_findings)
                if scenario in ("clean", "corrected") else None
            ),
            "clean_non_supported_claims": (
                sum(1 for value in verdicts.values()
                    if value.get("verdict") != "supported")
                if scenario in ("clean", "corrected") else None
            ),
            "agent_attempts": agent_attempts,
            "agent_retries": agent_retries,
            "agent_failed_attempts": failed_attempts,
            "agent_retry_rate": agent_retries / agent_attempts if agent_attempts else None,
            "tool_calls_started": tool_started,
            "tool_calls_completed": tool_completed,
            "tool_calls_failed": tool_failed,
            "tool_retries": tool_retries,
            "tool_success_rate": tool_completed / tool_started if tool_started else None,
            "guardrail_intervention_count": guardrail_interventions,
            "adversarial_challenge_count": len(challenges),
            "invariant_passed": invariant_passed,
            "invariant_applicable": len(invariant_applicable),
            "claims_without_verdict_ids": missing_verdicts,
            "deterministic_check_status": {
                key: (check_status or {}).get(key)
                for key in ("coverage_check", "timing_check",
                            "methodology_check", "integrity_check")
            },
        },
        "invariants": checks,
    }


def _score_stored_run(run_id: str, scenario: str, expectations: dict,
                      run_decision: str | None, run_error: dict | None,
                      duration_ms: int) -> dict:
    from fieldproof import reliability, store

    claims = store.all_(run_id, "claim")
    verdicts = store.all_(run_id, "verdict")
    findings = store.all_(run_id, "finding")
    challenges = store.all_(run_id, "challenge")
    check_status = store.all_(run_id, "check_status")
    events = sorted(store.all_(run_id, "execution_event").values(),
                    key=lambda event: event.get("timestamp_ns", 0))
    approval = store.get(run_id, "meta", "approval")
    scored = evaluate_records(
        scenario=scenario, claims=claims, verdicts=verdicts,
        findings=findings, challenges=challenges,
        evidence_exists=lambda evidence_id: store.lookup(run_id, evidence_id) is not None,
        events=events, approval=approval, run_decision=run_decision,
        run_error=run_error, expectations=expectations,
        check_status=check_status,
    )
    quality = reliability.assess_run_quality(run_id, store)
    runtime = store.get(run_id, "meta", "runtime") or {}
    reliability_metrics = reliability.reliability_summary(run_id, store)
    effective_degraded = bool(quality.get("degraded", False) or run_error)
    effective_status = ("failed" if run_error and not events else
                        "partial" if effective_degraded else
                        quality.get("execution_status"))
    scored.update({
        "run_id": run_id,
        "decision": run_decision,
        "execution_status": effective_status,
        "degraded": effective_degraded,
        "degradation_reasons": list(quality.get("degradation_reasons", [])) + (
            [f"evaluation_runner_error:{run_error.get('category', 'unknown')}"] if run_error else []
        ),
        "pipeline_reached_human_review": any(
            e.get("event_type") == "human_approval_requested" for e in events),
        "duration_ms": duration_ms,
        "started_at": runtime.get("started_at"),
        "finished_at": runtime.get("finished_at"),
        "provider_circuit": reliability_metrics.get("provider_circuit"),
        "reliability": {
            key: reliability_metrics.get(key)
            for key in ("agent_attempts", "agent_retry_count", "agent_failed_attempts",
                        "tool_failure_count", "agent_skipped_count", "error_categories")
        },
        "run_error": run_error,
        "verdicts": {cid: value.get("verdict") for cid, value in verdicts.items()},
    })
    return scored


def _verdict_consistency(runs: list[dict]) -> dict:
    completed = [run.get("verdicts", {}) for run in runs if run.get("verdicts")]
    if len(completed) < 2:
        return {"rate": None, "comparable_claims": 0, "comparisons": 0}
    common = set.intersection(*(set(item) for item in completed))
    comparisons = len(common) * (len(completed) - 1)
    if not comparisons:
        return {"rate": None, "comparable_claims": 0, "comparisons": 0}
    first = completed[0]
    equal = sum(
        1 for later in completed[1:] for claim_id in common
        if later.get(claim_id) == first.get(claim_id)
    )
    return {"rate": equal / comparisons, "comparable_claims": len(common),
            "comparisons": comparisons}


def _scenario_aggregate(scenario: str, runs: list[dict]) -> dict:
    if not runs:
        return {"scenario": scenario, "run_count": 0}
    metrics = [run.get("metrics", {}) for run in runs]
    invariant_results = [item for run in runs for item in run.get("invariants", [])]
    applicable = [item for item in invariant_results
                  if item.get("status") not in ("not_applicable", "not_evaluated")]
    passed = sum(item.get("status") == "passed" for item in applicable)
    ready = sum(bool(run.get("pipeline_reached_human_review")) and
                not run.get("degraded") for run in runs)
    failed_runs = sum(bool(run.get("run_error")) for run in runs)
    durations = [run["duration_ms"] for run in runs if run.get("duration_ms") is not None]
    retry_rates = [m["agent_retry_rate"] for m in metrics
                   if m.get("agent_retry_rate") is not None]
    tool_rates = [m["tool_success_rate"] for m in metrics
                  if m.get("tool_success_rate") is not None]
    citation_total = sum(m.get("citation_count", 0) for m in metrics)
    citation_valid = sum(m.get("citation_valid_count", 0) for m in metrics)
    expected_runs = [m for m in metrics if m.get("expected_rules") is not None]
    expected_hits = sum(len(m.get("expected_rules_hit") or []) for m in expected_runs)
    expected_total = sum(len(m.get("expected_rules") or []) for m in expected_runs)
    expected_misses = sum(len(m.get("expected_rules_missed") or []) for m in expected_runs)
    return {
        "scenario": scenario,
        "run_count": len(runs),
        "pipeline_ready_for_human_review": ready,
        "pipeline_ready_rate": ready / len(runs),
        "failed_runs": failed_runs,
        "degraded_runs": sum(bool(run.get("degraded")) for run in runs),
        "invariant_pass_rate": passed / len(applicable) if applicable else None,
        "invariants_passed": passed,
        "invariants_applicable": len(applicable),
        "citation_validity_rate": citation_valid / citation_total if citation_total else None,
        "citation_count": citation_total,
        "citation_invalid_count": citation_total - citation_valid,
        "expected_rule_detection_recall": expected_hits / expected_total if expected_total else None,
        "expected_rules_total": expected_total,
        "expected_rules_missed": expected_misses,
        "clean_false_positive_findings_mean": (
            sum(m.get("clean_false_positive_findings", 0) or 0 for m in metrics)
            / len(runs) if scenario in ("clean", "corrected") else None
        ),
        "mean_duration_ms": sum(durations) / len(durations) if durations else None,
        "mean_agent_retry_rate": sum(retry_rates) / len(retry_rates) if retry_rates else None,
        "mean_tool_success_rate": sum(tool_rates) / len(tool_rates) if tool_rates else None,
        "mean_expected_rule_precision": (
            sum(m["expected_rule_precision"] for m in metrics
                if m.get("expected_rule_precision") is not None)
            / max(1, sum(m.get("expected_rule_precision") is not None for m in metrics))
        ) if any(m.get("expected_rule_precision") is not None for m in metrics) else None,
        "mean_clean_non_supported_claims": (
            sum(m.get("clean_non_supported_claims", 0) or 0 for m in metrics)
            / len(runs) if scenario in ("clean", "corrected") else None
        ),
        "verdict_consistency": _verdict_consistency(runs),
    }


def _render_markdown(report: dict) -> str:
    lines = [
        "# FieldProof Evaluation Report",
        "",
        f"- **Created:** {report['created_at']}",
        f"- **Mode:** {report['mode']}",
        f"- **Scenarios:** {', '.join(report['scenarios'])}",
        f"- **Iterations per scenario:** {report['iterations']}",
        f"- **Build:** `{report['environment'].get('build', {}).get('build_sha', 'unknown')}`",
        f"- **Model:** `{report['environment'].get('model')}`",
        "",
        "> This report evaluates software behaviour on synthetic evidence fixtures. "
        "It does not measure or establish ecological scientific accuracy.",
        "",
        "## Scenario results",
        "",
        "| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for scenario in report["scenario_summary"]:
        def fmt(value):
            return "—" if value is None else f"{value:.1%}"
        lines.append(
            f"| {scenario['scenario']} | {scenario['run_count']} "
            f"| {scenario.get('pipeline_ready_for_human_review', 0)} "
            f"| {scenario.get('failed_runs', 0)} "
            f"| {scenario.get('degraded_runs', 0)} "
            f"| {fmt(scenario.get('invariant_pass_rate'))} "
            f"| {fmt(scenario.get('citation_validity_rate'))} |"
        )
    lines += ["", "## Run-level details", ""]
    for run in report["runs"]:
        lines += [
            f"### {run['scenario']} — iteration {run['iteration']}",
            "",
            f"- Run ID: `{run.get('run_id') or 'not created'}`",
            f"- Decision: `{run.get('decision')}`",
            f"- Pipeline reached human review: `{run.get('pipeline_reached_human_review', False)}`",
            f"- Execution status: `{run.get('execution_status', 'not_started')}`",
            f"- Duration: `{run.get('duration_ms')} ms`",
        ]
        if run.get("run_error"):
            lines.append(f"- Error category: `{run['run_error'].get('category')}`")
        lines += ["", "| Invariant | Status | Details |", "|---|---|---|"]
        for invariant in run.get("invariants", []):
            details = json.dumps(invariant.get("details", {}), sort_keys=True)
            lines.append(
                f"| {invariant['id']} — {invariant['name']} "
                f"| **{invariant['status']}** | `{details[:350]}` |"
            )
        lines.append("")
    lines += [
        "## Interpretation and limitations", "",
        "- Offline mode uses FieldProof's scripted OfflineModel. It validates "
        "plumbing, invariants, evidence resolution and deterministic checks; "
        "it is not a live model-quality benchmark.",
        "- Live mode calls the configured Gemini provider. Results depend on "
        "model version, provider availability, quota and prompt changes.",
        "- Expected deterministic-rule detection is scored only where the "
        "fixture includes explicit `expected_rules` ground truth.",
        "- Advanced scenarios without explicit expected rule labels are reported "
        "using software invariants, not invented precision/recall scores.",
        "- Verdict consistency compares repeated runs only on claim IDs common "
        "to every comparable run. It is not evidence of truth.",
        "- No single-agent heuristic agreement or overall ecological accuracy "
        "score is calculated.",
        "- The evaluation does not issue human approval. Runs stop at the "
        "human-review gate and remain pending.",
        "",
    ]
    return "\n".join(lines)


def _run_one(
    *, scenario: str, iteration: int, project_id: str, fixture: Path,
    expectations: dict, offline: bool, audit_callable=None,
) -> dict:
    from fieldproof import config, store

    fixture_hash = fixture_inventory(fixture)
    run_id_holder: dict[str, str] = {}

    def on_run_created(run_id: str) -> None:
        run_id_holder["run_id"] = run_id

    run_started = time.perf_counter()
    run_error = None
    run_decision = None
    try:
        if audit_callable is None:
            # Lazy import: pure scoring functions and help text remain usable
            # without importing ADK until an actual audit is executed.
            from fieldproof.cli import audit as audit_callable
        result = asyncio.run(audit_callable(
            project_id,
            offline=offline,
            decide=None,  # Never synthesize a human approval in a benchmark.
            on_run_created=on_run_created,
        ))
        if isinstance(result, dict):
            run_id_holder.setdefault("run_id", result.get("run_id"))
            run_decision = result.get("decision")
    except Exception as exc:
        from fieldproof.reliability import classify_failure
        decision = classify_failure(exc)
        run_error = {
            "error_type": type(exc).__name__,
            "category": decision.category,
            "retryable": decision.retryable,
            "reason_code": decision.reason_code,
        }

    duration_ms = int((time.perf_counter() - run_started) * 1000)
    run_id = run_id_holder.get("run_id")
    if run_id:
        scored = _score_stored_run(
            run_id, scenario, expectations, run_decision, run_error, duration_ms)
    else:
        scored = {
            "scenario": scenario,
            "metrics": {},
            "invariants": [],
            "run_id": None,
            "decision": run_decision,
            "execution_status": "failed_before_run_created" if run_error else "unknown",
            "degraded": bool(run_error),
            "degradation_reasons": [run_error["category"]] if run_error else [],
            "pipeline_reached_human_review": False,
            "duration_ms": duration_ms,
            "run_error": run_error or {"error_type": "NoRunCreated", "category": "no_run_created",
                                       "retryable": False, "reason_code": "missing_run_id"},
            "verdicts": {},
            "fixture_manifest": fixture_hash,
        }
        invariant_rows = []
        for item in load_invariants().get("global_invariants", []):
            state = "passed" if item.get("evaluator") == "pipeline_accounted" and run_error else (
                "failed" if item.get("evaluator") == "pipeline_accounted" else "not_evaluated"
            )
            invariant_rows.append(_invariant_result(
                item, state, {"reason": "audit run was not created",
                              "captured_runner_error": bool(run_error)}))
        scored["invariants"] = invariant_rows
        scored["project_id"] = project_id
        return {"iteration": iteration, **scored}

    scored.update({
        "iteration": iteration,
        "project_id": project_id,
        "fixture_manifest": fixture_hash,
        "fixture_expectations": expectations,
    })
    return scored


def run_suite(
    *, scenarios: list[str] | tuple[str, ...] = CORE_SCENARIOS,
    iterations: int = 1,
    live: bool = False,
    output_dir: Path | str | None = None,
    root: Path | None = None,
    audit_callable=None,
) -> dict:
    """Run the selected fixtures in an isolated temporary FieldProof store.

    No existing project directory, production local DB, or existing audit run
    is modified. Only the report files under output_dir persist.
    `audit_callable` is a test seam; normal use imports fieldproof.cli.audit.
    """
    from fieldproof import config

    scenarios = list(scenarios)
    if not scenarios or len(set(scenarios)) != len(scenarios):
        raise ValueError("select at least one unique scenario")
    unknown = sorted(set(scenarios) - set(ALL_SCENARIOS))
    if unknown:
        raise ValueError(f"unknown scenarios: {unknown}; valid: {list(ALL_SCENARIOS)}")
    if iterations < 1 or iterations > 25:
        raise ValueError("iterations must be between 1 and 25")
    if live and not os.getenv("GOOGLE_API_KEY"):
        raise ValueError("--live requires GOOGLE_API_KEY; no audit was started")

    invariant_config = load_invariants()
    root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    destination = Path(output_dir or (config.OUTPUT / "evaluations")).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    original_projects, original_output = config.PROJECTS, config.OUTPUT
    started_at = _utc_now()
    mode = "live_gemini" if live else "offline_scripted"
    all_runs: list[dict] = []
    fixture_digests: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="fieldproof-evaluation-") as tmp:
        # Resolve symlinks (e.g. macOS /var -> /private/var): project_dir()
        # resolves candidate paths, so an unresolved base would fail the
        # "inside PROJECTS" containment check on every run.
        workspace = Path(tmp).resolve()
        fixture_root = workspace / "fixtures"
        project_root = workspace / "projects"
        run_root = workspace / "runs"
        project_root.mkdir()
        run_root.mkdir()
        config.PROJECTS = project_root
        config.OUTPUT = run_root
        try:
            fixtures = build_synthetic_fixtures(fixture_root)
            for scenario in scenarios:
                source = fixtures[scenario]
                expectations = _fixture_expectations(source)
                fixture_digests[scenario] = fixture_inventory(source)
                sidecar = source / "manifest.json"
                fixture_digests[scenario]["expectations_sha256"] = (
                    _sha256(sidecar) if sidecar.is_file() else None
                )
                for iteration in range(1, iterations + 1):
                    project_id = f"eval_{scenario}_{iteration:03d}_{uuid.uuid4().hex[:6]}"
                    destination_project = project_root / project_id
                    shutil.copytree(
                        source, destination_project,
                        ignore=shutil.ignore_patterns("manifest.json"),
                    )
                    result = _run_one(
                        scenario=scenario,
                        iteration=iteration,
                        project_id=project_id,
                        fixture=destination_project,
                        expectations=expectations,
                        offline=not live,
                        audit_callable=audit_callable,
                    )
                    all_runs.append(result)

        finally:
            config.PROJECTS, config.OUTPUT = original_projects, original_output

    grouped = {
        scenario: [run for run in all_runs if run["scenario"] == scenario]
        for scenario in scenarios
    }
    scenario_summary = [_scenario_aggregate(scenario, grouped[scenario])
                        for scenario in scenarios]
    invariant_results = [item for run in all_runs for item in run.get("invariants", [])]
    applicable = [item for item in invariant_results
                  if item.get("status") not in ("not_applicable", "not_evaluated")]
    finished_at = _utc_now()
    try:
        from fieldproof import config as active_config
        build = active_config.build_info()
        model = active_config.MODEL
    except Exception:
        build, model = {"version": "unknown", "build_sha": "unknown"}, "unknown"
    invariants_digest = hashlib.sha256(
        Path(__file__).with_name("invariants.yaml").read_bytes()
    ).hexdigest()
    report = {
        "schema_version": 1,
        "evaluation_id": uuid.uuid4().hex,
        "created_at": started_at,
        "finished_at": finished_at,
        "mode": mode,
        "offline_is_scripted_not_live_ai": not live,
        "scientific_accuracy_claim": False,
        "scenarios": scenarios,
        "iterations": iterations,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "model": model,
            "build": build,
            "git_revision": _git_revision(root),
            "invariants_sha256": invariants_digest,
        },
        "fixture_manifests": fixture_digests,
        "execution_config": {
            "agent_retries": config.AGENT_RETRIES,
            "agent_timeout_seconds": config.AGENT_TIMEOUT,
            "agent_min_interval_seconds": config.AGENT_MIN_INTERVAL,
            "circuit_failure_threshold": config.AGENT_CIRCUIT_FAILURE_THRESHOLD,
        },
        "scenario_summary": scenario_summary,
        "suite_summary": {
            "run_count": len(all_runs),
            "pipeline_ready_for_human_review": sum(
                bool(run.get("pipeline_reached_human_review")) and not run.get("degraded")
                for run in all_runs),
            "failed_runs": sum(bool(run.get("run_error")) for run in all_runs),
            "degraded_runs": sum(bool(run.get("degraded")) for run in all_runs),
            "invariants_passed": sum(item.get("status") == "passed" for item in applicable),
            "invariants_failed": sum(item.get("status") == "failed" for item in applicable),
            "invariants_not_applicable": sum(
                item.get("status") == "not_applicable" for item in invariant_results),
            "invariants_not_evaluated": sum(
                item.get("status") == "not_evaluated" for item in invariant_results),
        },
        "runs": all_runs,
        "limitations": [
            "Synthetic software-behaviour evaluation; not ecological scientific accuracy.",
            "Offline mode uses OfflineModel and does not evaluate live model quality.",
            "Advanced scenarios without explicit expected-rule fixtures are not assigned precision/recall ground truth.",
            "No human approval is generated; each run stops at the human review gate.",
            "Live results depend on provider model, quota and availability.",
        ],
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    json_path = destination / f"fieldproof_evaluation_{mode}_{stamp}.json"
    markdown_path = destination / f"fieldproof_evaluation_{mode}_{stamp}.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str),
                         encoding="utf-8")
    markdown_path.write_text(_render_markdown(report), encoding="utf-8")
    report["output_files"] = {"json": str(json_path), "markdown": str(markdown_path)}
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate FieldProof against isolated synthetic ecological audit fixtures."
    )
    parser.add_argument(
        "legacy_iterations", nargs="?", type=int,
        help="deprecated positional form; prefer --iterations",
    )
    parser.add_argument(
        "--scenarios", default=",".join(CORE_SCENARIOS),
        help="comma-separated scenario IDs, or 'all' to include corrected control",
    )
    parser.add_argument("--iterations", type=int, default=None,
                        help="runs per scenario (1–25; default 1)")
    parser.add_argument("--live", action="store_true",
                        help="use configured live Gemini provider; requires GOOGLE_API_KEY")
    parser.add_argument("--output", type=Path, default=None,
                        help="directory for JSON and Markdown results")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scenarios = list(ALL_SCENARIOS if args.scenarios.strip().lower() == "all"
                     else (part.strip() for part in args.scenarios.split(",") if part.strip()))
    iterations = (args.iterations if args.iterations is not None
                  else args.legacy_iterations if args.legacy_iterations is not None
                  else 1)
    try:
        report = run_suite(
            scenarios=scenarios,
            iterations=iterations,
            live=args.live,
            output_dir=args.output,
        )
    except Exception as exc:
        print(f"evaluation failed: {type(exc).__name__}: {exc}")
        return 2
    print(json.dumps({
        "evaluation_id": report["evaluation_id"],
        "mode": report["mode"],
        "run_count": report["suite_summary"]["run_count"],
        "invariants_passed": report["suite_summary"]["invariants_passed"],
        "invariants_failed": report["suite_summary"]["invariants_failed"],
        "output_files": report["output_files"],
    }, indent=2))
    summary = report["suite_summary"]
    return 0 if (
        summary["invariants_failed"] == 0
        and summary["failed_runs"] == 0
        and summary["degraded_runs"] == 0
    ) else 1
