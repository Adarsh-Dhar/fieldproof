"""Append-only claim assessment history and evidence-lineage assembly.

This module does not perform model reasoning. It preserves each claim auditor
revision after deterministic guards run, captures adversarial-review outcomes,
and assembles the human/evidence records already stored by the audit workflow.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from . import store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _unique_ids(*groups) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for group in groups:
        for value in group or []:
            if not isinstance(value, str):
                continue
            value = value.strip()
            if value and value not in seen:
                seen.add(value)
                result.append(value)
    return result


def record_assessment(
    run_id: str,
    claim_id: str,
    *,
    round_number: int,
    proposed: dict | None,
    guarded: dict,
    guardrail_events: list[dict] | None = None,
    assessment_status: str = "success",
) -> dict:
    """Preserve one model proposal and its post-guard verdict as a revision."""
    existing = [
        item for item in store.all_(run_id, "claim_revision").values()
        if item.get("claim_id") == claim_id
    ]
    version = max((int(item.get("version", 0)) for item in existing), default=0) + 1
    proposed = proposed or {}
    guarded = guarded or {}
    evidence_for = list(guarded.get("evidence_for") or [])
    evidence_against = list(guarded.get("evidence_against") or [])
    missing = list(guarded.get("missing") or [])
    normalized_guards = [
        {
            "rule": item.get("details", {}).get("reason_code")
                    or item.get("rule"),
            "proposed_verdict": item.get("details", {}).get("proposed_verdict")
                                or item.get("proposed_verdict"),
            "final_verdict": item.get("details", {}).get("verdict")
                             or item.get("final_verdict"),
            "status": item.get("status", "intervened"),
            "event_id": item.get("event_id"),
        }
        for item in (guardrail_events or [])
    ]
    revision = {
        "revision_id": uuid.uuid4().hex,
        "run_id": run_id,
        "claim_id": claim_id,
        "version": version,
        "round": int(round_number),
        "actor": "claim_auditor",
        "assessment_status": assessment_status,
        "proposed_verdict": proposed.get("verdict"),
        "final_verdict": guarded.get("verdict", "cannot_assess"),
        "proposed_reasoning": str(proposed.get("reasoning") or "")[:20000],
        "final_reasoning": str(guarded.get("reasoning") or "")[:20000],
        "evidence_for": evidence_for,
        "evidence_against": evidence_against,
        "missing": missing,
        "safer_wording": str(guarded.get("safer_wording") or "")[:4000],
        "evidence_ids": _unique_ids(evidence_for, evidence_against, missing),
        "guardrail_events": normalized_guards,
        "timestamp": _now(),
    }
    store.put(run_id, "claim_revision", revision["revision_id"], revision)
    return revision


def record_adversarial_review(
    run_id: str,
    claim_id: str,
    *,
    round_number: int,
    result: str,
    question: str = "",
    challenge_reason: str = "",
    evidence_ids: list[str] | None = None,
    invalid_evidence_ids: list[str] | None = None,
) -> dict:
    """Append one adversarial decision without overwriting prior rounds."""
    event = {
        "event_id": uuid.uuid4().hex,
        "run_id": run_id,
        "claim_id": claim_id,
        "actor": "adversarial_reviewer",
        "round": int(round_number),
        "result": result,
        "question": str(question or "")[:12000],
        "challenge_reason": str(challenge_reason or "")[:120],
        "evidence_ids": _unique_ids(evidence_ids),
        "invalid_evidence_ids": _unique_ids(invalid_evidence_ids),
        "timestamp": _now(),
    }
    store.put(run_id, "claim_deliberation_event", event["event_id"], event)
    return event


def _claim_finding_ids(run_id: str, claim: dict) -> set[str]:
    claim_id = claim.get("claim_id")
    quote = " ".join(str(claim.get("quote") or "").casefold().split())
    result: set[str] = set()
    for finding_id, finding in store.all_(run_id, "finding").items():
        explicit_claim_id = finding.get("claim_id")
        explicit_claim_ids = set(finding.get("claim_ids") or [])
        if explicit_claim_id or explicit_claim_ids:
            if explicit_claim_id == claim_id or claim_id in explicit_claim_ids:
                result.add(finding_id)
            # Do not use quote matching to override an explicit association
            # with a different claim (two report claims can quote identical
            # text while having distinct provenance).
            continue
        subject = " ".join(str(finding.get("subject") or "").casefold().split())
        if finding.get("node") == "claim" and quote and subject == quote:
            result.add(finding_id)
    return result


def build_history(run_id: str, claim_id: str) -> dict | None:
    """Return one claim's revisions, challenges, human decisions and evidence links."""
    claim = store.get(run_id, "claim", claim_id)
    if claim is None:
        return None

    revisions = [
        item for item in store.all_(run_id, "claim_revision").values()
        if item.get("claim_id") == claim_id
    ]
    revisions.sort(key=lambda item: (item.get("version", 0), item.get("timestamp", "")))

    deliberation_events = [
        item for item in store.all_(run_id, "claim_deliberation_event").values()
        if item.get("claim_id") == claim_id
    ]
    deliberation_events.sort(key=lambda item: (item.get("timestamp", ""), item.get("event_id", "")))

    # Retain compatibility with audits created before this append-only history
    # existed. Their stored review/challenge records still provide a truthful
    # partial timeline, but they are not presented as versioned revisions.
    legacy_reviews = [
        item for item in store.all_(run_id, "review").values()
        if item.get("claim_id") == claim_id
    ]
    legacy_challenges = [
        item for item in store.all_(run_id, "challenge").values()
        if item.get("claim_id") == claim_id
    ]
    # Older workflow versions wrote one `review` record and, for a
    # challenge, a matching `challenge` record. Merge their details into one
    # timeline event. Also support partially migrated runs without duplicating
    # a round already captured by the new append-only event store.
    legacy_challenge_by_round = {
        int(item.get("round", -1)): item for item in legacy_challenges
    }
    captured = {
        (int(item.get("round", -1)), str(item.get("result", "")))
        for item in deliberation_events
    }
    for item in legacy_reviews:
        result = str(item.get("result", "unknown"))
        key = (int(item.get("round", -1)), result)
        if key in captured:
            continue
        matching_challenge = legacy_challenge_by_round.get(key[0], {})
        deliberation_events.append({
            **matching_challenge,
            **item,
            "event_id": f"legacy-review-{item.get('claim_id')}-{item.get('round')}",
            "actor": "adversarial_reviewer",
            "result": result,
            "challenge_reason": (matching_challenge.get("challenge_reason")
                                 or item.get("challenge_reason", "")),
            "timestamp": item.get("timestamp", "") or
                        matching_challenge.get("timestamp", ""),
            "legacy_record": True,
        })
        captured.add(key)
    for item in legacy_challenges:
        key = (int(item.get("round", -1)), "challenged")
        if key in captured:
            continue
        deliberation_events.append({
            **item,
            "event_id": f"legacy-challenge-{item.get('claim_id')}-{item.get('round')}",
            "actor": "adversarial_reviewer",
            "result": "challenged",
            "timestamp": item.get("timestamp", ""),
            "legacy_record": True,
        })
        captured.add(key)
    # Only challenge records not represented by a review event remain in the
    # separate compatibility list.
    represented_rounds = {
        int(item.get("round", -1)) for item in deliberation_events
        if item.get("legacy_record")
    }
    legacy_challenges = [
        item for item in legacy_challenges
        if int(item.get("round", -2)) not in represented_rounds
    ]
    deliberation_events.sort(key=lambda item: (item.get("timestamp", ""), item.get("event_id", "")))

    findings = store.all_(run_id, "finding")
    finding_ids = _claim_finding_ids(run_id, claim)
    related_findings = [findings[fid] for fid in sorted(finding_ids) if fid in findings]

    human_reviews = [
        item for item in store.all_(run_id, "human_review_event").values()
        if item.get("finding_id") in finding_ids
        or item.get("claim_id") == claim_id
        or claim_id in (item.get("claim_ids") or [])
    ]
    human_reviews.sort(key=lambda item: (item.get("timestamp", ""), item.get("event_id", "")))

    evidence_requests = [
        item for item in store.all_(run_id, "evidence_request").values()
        if item.get("finding_id") in finding_ids
        or item.get("claim_id") == claim_id
        or claim_id in (item.get("claim_ids") or [])
    ]
    request_ids = {item.get("id") for item in evidence_requests}
    request_events = [
        item for item in store.all_(run_id, "evidence_request_event").values()
        if item.get("request_id") in request_ids
    ]
    request_events.sort(key=lambda item: (item.get("timestamp", ""), item.get("event_id", "")))

    actions = [
        item for finding_id, item in store.all_(run_id, "action").items()
        if finding_id in finding_ids or item.get("finding_id") in finding_ids
    ]
    action_tracking = store.all_(run_id, "action_status_latest")
    for action in actions:
        tracking = action_tracking.get(action.get("finding_id"), {})
        action["tracking"] = tracking
    remediation_events = [
        item for item in store.all_(run_id, "action_status_event").values()
        if item.get("finding_id") in finding_ids
        or item.get("claim_id") == claim_id
        or claim_id in (item.get("claim_ids") or [])
    ]
    remediation_events.sort(key=lambda item: (item.get("timestamp", ""), item.get("event_id", "")))

    lineage: dict[tuple[str, str], dict] = {}

    def add_evidence(evidence_id: str, relationship: str,
                     source_run_id: str | None = None) -> None:
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            return
        eid = evidence_id.strip()
        source = source_run_id or run_id
        key = (source, eid)
        record = lineage.setdefault(key, {
            "evidence_id": eid,
            "source_run_id": source,
            "relationships": [],
            "exists": False,
            "source_file": None,
            "source_row": None,
            "source_page": None,
            "sha256": None,
        })
        if relationship not in record["relationships"]:
            record["relationships"].append(relationship)
        doc = store.lookup(source, eid)
        if doc is not None:
            record["exists"] = True
            record["source_file"] = doc.get("source_file") or doc.get("file")
            record["source_row"] = doc.get("source_row")
            record["source_page"] = doc.get("page")
            record["sha256"] = doc.get("file_sha256") or doc.get("sha256")

    for revision in revisions:
        for evidence_id in revision.get("evidence_for", []):
            add_evidence(evidence_id, "supports_claim")
        for evidence_id in revision.get("evidence_against", []):
            add_evidence(evidence_id, "contradicts_or_limits_claim")
        for evidence_id in revision.get("missing", []):
            add_evidence(evidence_id, "missing_or_requested")
    for event in deliberation_events:
        for evidence_id in event.get("evidence_ids", []):
            add_evidence(evidence_id, "adversarial_review")
        for evidence_id in event.get("invalid_evidence_ids", []):
            add_evidence(evidence_id, "invalid_adversarial_reference")
    for challenge in legacy_challenges:
        for evidence_id in challenge.get("evidence_ids", []):
            add_evidence(evidence_id, "legacy_adversarial_review")
    # Older runs may not have versioned revisions. Keep their currently stored
    # evidence references visible rather than returning an empty lineage graph.
    current_verdict = store.get(run_id, "verdict", claim_id) or {}
    for evidence_id in current_verdict.get("evidence_for", []):
        add_evidence(evidence_id, "current_verdict_support")
    for evidence_id in current_verdict.get("evidence_against", []):
        add_evidence(evidence_id, "current_verdict_limitation")
    for evidence_id in current_verdict.get("missing", []):
        add_evidence(evidence_id, "current_verdict_missing")
    for human_event in human_reviews:
        sources = human_event.get("evidence_sources") or {}
        for evidence_id in human_event.get("evidence_ids", []):
            add_evidence(evidence_id, "human_review", sources.get(evidence_id))
    for request in evidence_requests:
        for evidence_id in request.get("evidence_ids", []):
            add_evidence(evidence_id, "evidence_request_fulfilment",
                         request.get("submission_run_id"))
    for event in request_events:
        for evidence_id in event.get("evidence_ids", []):
            add_evidence(evidence_id, "evidence_request_event",
                         event.get("submission_run_id"))
    for event in remediation_events:
        for evidence_id in event.get("evidence_ids", []):
            add_evidence(evidence_id, "human_remediation_progress")
    claim_evidence_id = claim.get("evidence_id")
    source_file_id = claim.get("source_file_id")
    if claim_evidence_id:
        add_evidence(str(claim_evidence_id), "original_claim_source")
    if source_file_id:
        add_evidence(str(source_file_id), "original_claim_source_file")
    if int(claim.get("page") or 0) > 0:
        add_evidence(f"DOC-p{int(claim['page'])}", "original_claim_source")

    timeline: list[dict] = []
    for revision in revisions:
        timeline.append({
            "timeline_id": revision["revision_id"],
            "event_type": "assessment",
            "timestamp": revision.get("timestamp", ""),
            "actor": revision.get("actor", "claim_auditor"),
            "round": revision.get("round", 0),
            "version": revision.get("version", 0),
            "status": revision.get("assessment_status"),
            "proposed_verdict": revision.get("proposed_verdict"),
            "final_verdict": revision.get("final_verdict"),
            "reasoning": revision.get("final_reasoning"),
            "evidence_ids": revision.get("evidence_ids", []),
            "guardrail_events": revision.get("guardrail_events", []),
        })
    for event in deliberation_events:
        timeline.append({
            "timeline_id": event.get("event_id"),
            "event_type": "adversarial_review",
            "timestamp": event.get("timestamp", ""),
            "actor": event.get("actor", "adversarial_reviewer"),
            "round": event.get("round", 0),
            "status": event.get("result", "unknown"),
            "question": event.get("question", ""),
            "reason_code": event.get("challenge_reason", ""),
            "evidence_ids": event.get("evidence_ids", []),
            "invalid_evidence_ids": event.get("invalid_evidence_ids", []),
            "legacy_record": event.get("legacy_record", False),
        })
    for event in human_reviews:
        timeline.append({
            "timeline_id": event.get("event_id"),
            "event_type": "human_review",
            "timestamp": event.get("timestamp", ""),
            "actor": event.get("reviewer", "Reviewer"),
            "status": event.get("decision", "unknown"),
            "actor_role": event.get("actor_role") or event.get("declared_role"),
            "rationale": event.get("rationale", ""),
            "finding_id": event.get("finding_id"),
            "evidence_ids": event.get("evidence_ids", []),
        })
    for event in request_events:
        timeline.append({
            "timeline_id": event.get("event_id"),
            "event_type": "evidence_request",
            "timestamp": event.get("timestamp", ""),
            "actor": event.get("reviewer", "Reviewer"),
            "status": event.get("event", "unknown"),
            "request_id": event.get("request_id"),
            "note": event.get("note", ""),
            "evidence_ids": event.get("evidence_ids", []),
        })
    for event in remediation_events:
        timeline.append({
            "timeline_id": event.get("event_id"),
            "event_type": "remediation_progress",
            "timestamp": event.get("timestamp", ""),
            "actor": event.get("reviewer", "Reviewer"),
            "status": event.get("status", "unknown"),
            "note": event.get("note", ""),
            "finding_id": event.get("finding_id"),
            "evidence_ids": event.get("evidence_ids", []),
        })
    timeline.sort(key=lambda item: (item.get("timestamp", ""), item.get("timeline_id") or ""))

    current_verdict = store.get(run_id, "verdict", claim_id) or {}
    current_review_status = store.get(run_id, "review_status", claim_id)
    return {
        "run_id": run_id,
        "claim": claim,
        "current_verdict": current_verdict,
        "current_review_status": current_review_status,
        "revisions": revisions,
        "adversarial_events": deliberation_events,
        "legacy_challenges": legacy_challenges,
        "human_reviews": human_reviews,
        "related_findings": related_findings,
        "evidence_requests": evidence_requests,
        "evidence_request_events": request_events,
        "remediation_actions": actions,
        "remediation_events": remediation_events,
        "timeline": timeline,
        "evidence_lineage": sorted(
            lineage.values(),
            key=lambda item: (item["evidence_id"], item["source_run_id"]),
        ),
        "history_complete": bool(revisions),
    }
