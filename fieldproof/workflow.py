"""The ADK graph: ingest -> intake -> 4 checks -> join -> audit <-> review -> plan -> approval."""
import asyncio
import contextvars
import functools
import inspect
import json
import logging
import random
import re
import time
import uuid
import weakref
from datetime import datetime, timezone

from google.adk import Context, Event, Workflow
from google.adk.events import RequestInput
from google.adk.workflow import START, JoinNode, node
from pydantic import ValidationError

from . import agents, checks, config, deliberation, observability, reliability, report, store
from .ingest import ingest, records
from .surveys.registry import DEFAULT_ID, get_module, module_for_run
from .surveys.rulebooks import load_rulebook

log = logging.getLogger("fieldproof")
squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()


class AuditCancelled(Exception):
    """Raised when a user-requested cancellation stops the workflow.

    Cancellation is cooperative: nodes and agent calls check a shared
    threading.Event between units of work and unwind through this typed
    exception. It is never a finding, a provider failure, or a reviewer
    rejection — completed stages and partial findings stay on record.
    """

_NOT_ASSESSED_CACHE: dict[str, frozenset] = {}


def _not_assessed_rule_ids(module_id: str) -> frozenset:
    """Rule ids the module's rulebook declares as not_assessed."""
    if module_id not in _NOT_ASSESSED_CACHE:
        try:
            ids = frozenset(
                r["id"] for r in load_rulebook(module_id)["rules"]
                if r.get("rule_type") == "not_assessed")
        except Exception:
            ids = frozenset()
        _NOT_ASSESSED_CACHE[module_id] = ids
    return _NOT_ASSESSED_CACHE[module_id]


def _norm_quote_text(s: str) -> str:
    """Normalise quotes for comparison: case/space plus quote marks and dashes."""
    s = (s or "").replace("’", "'").replace("‘", "'") \
        .replace("“", '"').replace("”", '"') \
        .replace("‐", "-").replace("‑", "-").replace("‒", "-") \
        .replace("–", "-").replace("—", "-").replace("−", "-")
    return squash(s)


def _quote_in_text(quote: str, text: str) -> bool:
    """Verbatim-source check tolerant of punctuation/whitespace differences.

    First tries the normalised substring match; falls back to an
    alphanumeric-only comparison so near-verbatim quotes (different dashes,
    quote marks, punctuation) are not dropped as fabricated.
    """
    if not (quote or "").strip():
        return False
    nq, nt = _norm_quote_text(quote), _norm_quote_text(text)
    if nq and nq in nt:
        return True
    alnum = lambda s: re.sub(r"[^a-z0-9]+", " ", _norm_quote_text(s)).strip()
    q, t = alnum(quote), alnum(text)
    return bool(q) and q in t

# An absolute absence claim can never be established by finite survey records.
# Observed non-detections ("no bats were recorded during the surveys") are a
# different, weaker claim and must NOT match these patterns.
NON_DETECTION = re.compile(
    r"\bno\b[^.]{0,60}\b(recorded|observed|detected|heard|seen|noted|logged|"
    r"entered|captured)\b|\bnot\s+(recorded|observed|detected|found)\b", re.I)
ABSOLUTE_ABSENCE = re.compile(
    r"\bno\s+(bats?|chiroptera)\b[^.]{0,40}\b(are|is|'?re|were|exists?|occurs?)"
    r"\s+(present|on\b|using|inhabiting|found|live|absent)\b"
    r"|\b(bats?|chiroptera)\b[^.]{0,30}\b(are|is|'?re|were)\s+absent\b"
    r"|\babsence\s+of\s+(bats?|chiroptera)\b"
    r"|\bno\s+(bat|chiropteran)\s+population\b[^.]{0,40}\b(exists?|occurs?|present|found)\b"
    r"|\b(site|area|development|land|boundary|survey\s+area)\b[^.]{0,50}"
    r"\b(contains?|holds?|supports?|has|comprises?)\s+no\s+(bats?|chiroptera)\b"
    r"|\bbat[- ]free\b|\bsupports?\s+no\s+bats?\b"
    r"|\bno\s+evidence\s+that\s+(bats?|chiroptera)\s+(are|is|were|occur|exist|live)"
    r"|\b(completely|entirely|totally|wholly)\s+devoid\s+of\s+(bat|bats|bat activity|chiroptera)\b"
    r"|\bno\s+bats?\s+(exist|occur|live|inhabit)\b"
    r"|\bthere\s+are\s+no\s+(bats?|chiroptera)\b",
    re.I)

def absence_pattern(taxa: str) -> re.Pattern:
    """ABSOLUTE_ABSENCE for another taxon group, named by the regex `taxa`."""
    t = rf"(?:{taxa})"
    return re.compile(
        rf"\bno\s+{t}\b[^.]{{0,40}}\b(are|is|'?re|were|exists?|occurs?)"
        r"\s+(present|on\b|using|inhabiting|found|live|absent)\b"
        rf"|\b{t}\b[^.]{{0,30}}\b(are|is|'?re|were)\s+absent\b"
        rf"|\babsence\s+of\s+{t}\b"
        rf"|\bno\s+(bat|chiropteran|{taxa})\s+population\b[^.]{{0,40}}\b(exists?|occurs?|present|found)\b"
        r"|\b(site|area|development|land|boundary|survey\s+area)\b[^.]{0,50}"
        rf"\b(contains?|holds?|supports?|has|comprises?)\s+no\s+{t}\b"
        rf"|\b{t}[- ]free\b|\bsupports?\s+no\s+{t}\b"
        rf"|\bno\s+evidence\s+that\s+{t}\s+(are|is|were|occur|exist|live)"
        rf"|\b(completely|entirely|totally|wholly)\s+devoid\s+of\s+({taxa}|bat activity)\b"
        rf"|\bno\s+{t}\s+(exist|occur|live|inhabit)\b"
        rf"|\bthere\s+are\s+no\s+{t}\b",
        re.I)


ACTION_TYPES = {"supply_evidence", "correct_wording", "provide_justification",
                "arrange_documentation", "additional_survey", "expert_review"}
ACTION_PRIORITIES = {"critical", "high", "medium", "low"}
RETRYABLE = ("429", "500", "502", "503", "504", "unavailable", "timed out",
             "timeout", "connection", "rate limit", "overloaded")
FATAL = ("quota", "resource_exhausted", "billing", "permission_denied",
         "permission denied", "invalid", "malformed", "unauthorized",
         "unauthenticated", "not found")

try:
    # Private ADK module; pinned version, but guard anyway so a future ADK
    # rename degrades to the old behaviour instead of breaking import.
    from google.adk.workflow._errors import DynamicNodeFailError as _DNFE
except Exception:  # pragma: no cover
    _DNFE = ()


def _unwrap_agent_error(exc: Exception) -> Exception:
    """Unwrap ADK dynamic-node failures to the real underlying exception.

    ctx.run_node raises DynamicNodeFailError("Dynamic node X failed") whose
    message hides the cause (e.g. a Gemini 503). The original exception is on
    .error; without unwrapping, transient errors look non-retryable and the
    persisted agent_error records only the useless wrapper text.
    """
    depth = 0
    while isinstance(exc, _DNFE) and getattr(exc, "error", None) is not None \
            and depth < 5:
        exc = exc.error
        depth += 1
    return exc


def _retry_after_seconds(exc) -> float | None:
    """Best-effort Retry-After extraction from an exception or its response."""
    if exc is None:
        return None
    for attr in ("retry_after", "retry_after_seconds"):
        v = getattr(exc, attr, None)
        if isinstance(v, (int, float)):
            return max(0.0, float(v))
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    m = re.search(r"retry[-_ ]?(?:after|in|delay)\D{0,24}(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)?",
                  str(exc), re.I)
    return max(0.0, float(m.group(1))) if m else None


def _retry_delay(attempt: int, exc=None) -> float:
    """Bounded exponential backoff with jitter; honours Retry-After."""
    hinted = _retry_after_seconds(exc)
    if hinted is not None:
        return max(0.0, min(120.0, hinted))
    base = min(30.0, 2.0 ** attempt)
    return base * (0.5 + random.random())


def _status(run: str, key: str, value: str) -> None:
    store.put(run, "check_status", key, value)


# The stage a node is currently executing, so an unexpected exception can
# still close it. ContextVars are per-asyncio-Task, so parallel check nodes
# each see their own scope.
_stage_scope: contextvars.ContextVar = contextvars.ContextVar(
    "fieldproof_open_stage", default=None)


def _begin_stage(run: str, actor: str, **emit_kwargs) -> str:
    """Open a stage: emit stage_started and remember it for the failure guard."""
    op = uuid.uuid4().hex
    _stage_scope.set({"run": run, "actor": actor, "operation_id": op,
                      "started": time.monotonic()})
    observability.emit(run, "stage_started", actor_type="stage", actor=actor,
                       operation_id=op, **emit_kwargs)
    return op


def _fail_open_stage(exc: BaseException) -> None:
    """Close the open stage and the workflow after an unexpected error.

    Nodes record their own expected failures; this catches whatever escapes
    so a stage_started never dangles without a terminal event. Stages that
    already recorded a terminal event are left alone.
    """
    scope = _stage_scope.get()
    run = (scope or {}).get("run")
    if not run:
        return
    events = list(store.all_(run, "execution_event").values())
    terminal = {"stage_completed", "stage_failed", "stage_skipped",
                "stage_cancelled"}
    op = scope.get("operation_id")
    if op and not any(e.get("operation_id") == op
                      and e.get("event_type") in terminal for e in events):
        cancelled = isinstance(exc, AuditCancelled)
        observability.emit(
            run, "stage_cancelled" if cancelled else "stage_failed",
            actor_type="stage",
            actor=scope.get("actor", "workflow"), operation_id=op,
            status="cancelled" if cancelled else "failed",
            duration_ms=int((time.monotonic() - scope["started"]) * 1000),
            error=exc)
    terminal_workflow = {"workflow_failed", "workflow_cancelled",
                         "workflow_completed"}
    if not any(e.get("event_type") in terminal_workflow for e in events):
        observability.emit(
            run, "workflow_cancelled" if isinstance(exc, AuditCancelled)
            else "workflow_failed",
            actor_type="workflow",
            actor="fieldproof",
            status="cancelled" if isinstance(exc, AuditCancelled) else "failed",
            error=exc)


def _guard_stage(fn):
    """Ensure an unexpected node exception closes the open stage + workflow."""
    if inspect.isasyncgenfunction(fn):
        @functools.wraps(fn)
        async def gen_wrapper(*args, **kwargs):
            try:
                async for item in fn(*args, **kwargs):
                    yield item
            except Exception as exc:
                _fail_open_stage(exc)
                raise
        return gen_wrapper
    if asyncio.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def async_wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                _fail_open_stage(exc)
                raise
        return async_wrapper

    @functools.wraps(fn)
    def sync_wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            _fail_open_stage(exc)
            raise
    return sync_wrapper


def _is_absolute_absence(claim: dict, module=None) -> bool:
    """True only for claims of absolute absence, not observed non-detections.

    "No bats were recorded during the surveys" describes what was observed;
    "the site contains no bats" asserts an absolute state. The latter — and
    equivalents — can never be supported by finite survey records.
    """
    if claim.get("type") == "species_absence":
        return True
    quote = str(claim.get("quote", "") or "")
    # A compound sentence can describe a non-detection and then make an
    # absolute ecological assertion (e.g. "No bats were detected; the site
    # is completely devoid of bat activity"). Never let the weaker phrase
    # short-circuit the stronger statement elsewhere in the same quotation.
    pattern = (ABSOLUTE_ABSENCE if module is None or module.id == DEFAULT_ID
               else absence_pattern(module.taxon_pattern))
    return bool(pattern.search(quote))


def _valid_ids(run: str, ids: list) -> list:
    return [i for i in ids if store.lookup(run, i) is not None]


def _finding_citations(run: str, finding: dict) -> list:
    """Original evidence records behind a finding, never the finding ID itself."""
    ids = [e for e in finding.get("evidence", []) if store.lookup(run, e)]
    subject = finding.get("subject")
    if subject and store.lookup(run, subject) and subject not in ids:
        ids.append(subject)
    return ids


def _normalize_citations(run: str, ids: list):
    """Resolve model citations to citable evidence IDs.

    Finding IDs (F-...) are audit outputs, not evidence. When a model cites one,
    expand it to the original records that finding relied on; only genuinely
    unknown IDs remain invalid.
    """
    out, invalid, expanded = [], [], {}
    for raw in ids or []:
        cited = str(raw)
        if store.lookup(run, cited) is not None:
            if cited not in out:
                out.append(cited)
            continue
        finding = store.get(run, "finding", cited)
        evidence = _finding_citations(run, finding) if finding else []
        if not evidence:
            invalid.append(cited)
            continue
        expanded[cited] = evidence
        for e in evidence:
            if e not in out:
                out.append(e)
    return out, invalid, expanded


def _sanitize_finding(run: str, f: dict):
    """Validate a check finding's evidence references.

    Returns (finding_or_None, bad_ids). A finding that cites evidence which
    does not resolve is REJECTED — never silently repaired into something that
    looks valid. The rejection is recorded as a traceable evidence note plus
    an invalid_finding record, and the caller marks the stage incomplete.
    """
    bad = [i for i in f.get("evidence", []) if store.lookup(run, i) is None]
    if not bad:
        return f, []
    log.warning("finding %s cited unknown evidence %s — rejected", f["id"], bad)
    note_id = f"NOTE-{f['id']}"
    store.put(run, "evidence", note_id, {
        "kind": "note", "note": "invalid_evidence_citation",
        "finding_id": f["id"], "invalid_ids": bad,
        "source_file": "", "locator": "workflow validation",
        "detail": "A deterministic finding cited evidence IDs that do not "
                  "resolve to any submitted record; the finding was rejected "
                  "rather than presented as verified."})
    store.put(run, "invalid_finding", f["id"],
              {**f, "invalid_evidence": bad, "validation_note": note_id})
    return None, bad


def _claim_scope(claim: dict) -> set:
    """Evidence/record IDs a claim is about: itself plus IDs in its quote."""
    scope = {claim.get("claim_id", ""), claim.get("evidence_id", "")}
    scope.update(re.findall(r"\b(?:OBS|SV)-\d+\b|\bDOC-p\d+\b",
                            claim.get("quote", "")))
    return {s for s in scope if s}


def _finding_relevant(f: dict, claim: dict, scope: set) -> bool:
    """Whether a finding bears on this claim.

    Findings about 'site' or 'report' are global; everything else must share a
    record ID with the claim so an unrelated critical finding cannot
    automatically downgrade every claim.
    """
    if f.get("subject") in ("site", "report") or f.get("node") == "report":
        return True
    if f.get("subject") in scope or f.get("rule") in scope:
        return True
    if scope & set(f.get("evidence", [])):
        return True
    # claim-node findings use the squashed claim quote as their subject
    if f.get("node") == "claim" and f.get("subject") and \
            squash(f["subject"]) == squash(claim.get("quote", "")):
        return True
    return False


def _guard_intervention(run: str, claim: dict, rule: str,
                        proposed: str, v: dict) -> dict | None:
    """Record one deterministic guardrail decision, including no-op rejection."""
    final_verdict = v.get("verdict")
    return observability.emit(
        run, "guardrail_intervention", actor_type="decision",
        actor="deterministic_guard",
        status="intervened" if proposed != final_verdict else "citation_rejected",
        details={"claim_id": claim.get("claim_id"), "reason_code": rule,
                 "proposed_verdict": proposed, "verdict": final_verdict})


def guard(run: str, claim: dict, v: dict,
          interventions: list[dict] | None = None) -> dict:
    """Code limits on what the model may conclude.

    When ``interventions`` is supplied, append the exact deterministic events
    that changed or constrained this assessment so the revision record can
    show model proposal versus guarded result.
    """
    def record_intervention(rule: str, proposed: str) -> None:
        event = _guard_intervention(run, claim, rule, proposed, v)
        if event is not None and interventions is not None:
            interventions.append(event)
    evidence_for, bad_for, expanded_for = _normalize_citations(
        run, v.get("evidence_for", []))
    evidence_against, bad_against, expanded_against = _normalize_citations(
        run, v.get("evidence_against", []))
    v["evidence_for"], v["evidence_against"] = evidence_for, evidence_against
    expanded = {**expanded_for, **expanded_against}
    if expanded:
        v["resolved_citations"] = expanded
    bad = bad_for + bad_against
    if bad:
        proposed = v["verdict"]
        v.update(verdict="cannot_assess",
                 reasoning=f"Rejected: cited unknown evidence {bad}. " + v["reasoning"])
        record_intervention("unknown_evidence_citations", proposed)

    module = module_for_run(run)
    # An absolute absence claim can never be 'supported' by survey records.
    if _is_absolute_absence(claim, module) and v["verdict"] in ("supported", "partly_supported"):
        proposed = v["verdict"]
        v.update(verdict="cannot_assess",
                 reasoning="Capped by rule: finite survey records cannot establish an "
                           "absolute species absence. " + v["reasoning"])
        record_intervention("absolute_absence_cap", proposed)

    # An observed non-detection cannot stand over critical or unassessed gaps
    # that are RELEVANT to this claim — an unrelated critical finding does not
    # automatically downgrade every claim.
    scope = _claim_scope(claim)
    if module.experimental:
        # New modules use their own record IDs, not OBS-/SV- numbering.
        scope |= {i for i in store.evidence_ids(run) if re.search(
            rf"(?<![\w-]){re.escape(i)}(?![\w-])", claim.get("quote", ""))}
    gaps = [f for f in store.all_(run, "finding").values()
            if (f["severity"] == "critical" or f["status"] in ("unknown", "not_run"))
            and _finding_relevant(f, claim, scope)]
    if claim.get("type") in ("absence", "species_absence") and gaps \
            and v["verdict"] in ("supported", "partly_supported"):
        proposed = v["verdict"]
        v.update(verdict="not_supported",
                 reasoning="Capped by rule: a non-detection cannot be confirmed over "
                           "critical or unassessed survey gaps relevant to this "
                           "claim. " + v["reasoning"])
        record_intervention("non_detection_over_gaps", proposed)

    # Without encoded protocol rules — or while any not_assessed rule still
    # fires for this run — survey adequacy is unassessed, so a
    # non-detection can be at most partly supported.
    unassessed = any(
        f.get("rule") in _not_assessed_rule_ids(module.id)
        for f in store.all_(run, "finding").values())
    if (not module.protocol_rules_encoded or unassessed) \
            and v["verdict"] == "supported" \
            and claim.get("type") in ("absence", "species_absence"):
        proposed = v["verdict"]
        v.update(verdict="partly_supported",
                 reasoning="Capped by rule: this module does not assess survey "
                           "effort or protocol. " + v["reasoning"])
        record_intervention("protocol_not_assessed", proposed)

    # 'supported' requires at least one valid supporting evidence reference.
    if v["verdict"] == "supported" and not _valid_ids(run, v.get("evidence_for", [])):
        proposed = v["verdict"]
        v.update(verdict="cannot_assess",
                 reasoning="Downgraded: a 'supported' verdict requires at least one "
                           "valid supporting evidence reference. " + v["reasoning"])
        record_intervention("missing_supporting_evidence", proposed)
    return v


def build_workflow(model=None, offline: bool = False, on_run_created=None,
                   fault_injector=None, cancel_event=None,
                   api_key: str | None = None) -> Workflow:
    nbw_team = agents.build(model, api_key=api_key)
    # One team per module, so module context sits in the trusted system
    # instruction, never in the payload that agents are told to treat as data.
    teams = {DEFAULT_ID: nbw_team}

    def _cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    def _check_cancel(run: str) -> None:
        """Cooperative cancellation checkpoint between units of work.

        Emits the terminal workflow_cancelled event itself when no stage is
        open (e.g. a checkpoint before _begin_stage), so the cancellation is
        always recorded in the append-only execution history.
        """
        if not _cancelled():
            return
        exc = AuditCancelled(
            f"audit {run or 'run'} cancelled by user request")
        if run:
            try:
                events = store.all_(run, "execution_event").values()
                if not any(e.get("event_type") == "workflow_cancelled"
                           for e in events):
                    observability.emit(
                        run, "workflow_cancelled", actor_type="workflow",
                        actor="fieldproof", status="cancelled", error=exc)
            except Exception:
                pass
        raise exc

    async def _interruptible_sleep(run: str, seconds: float) -> None:
        """Sleep in short slices so a cancellation is honoured promptly
        even inside retry backoff."""
        deadline = time.monotonic() + max(0.0, seconds)
        while True:
            _check_cancel(run)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(0.25, remaining))

    def _team(run: str) -> dict:
        module = module_for_run(run) if run else get_module(DEFAULT_ID)
        if module.id not in teams:
            teams[module.id] = agents.build(model, module, api_key=api_key)
        return teams[module.id]
    # Pace LLM calls so bursts of agent nodes stay under per-minute API rate
    # limits. Shared across all ask() calls in this workflow. asyncio.Lock is
    # bound to the event loop that first contends on it, and this workflow can
    # be driven by different loops (e.g. the module-level root_agent in
    # agent.py, or Runner.run() which calls asyncio.run per invocation) — so
    # keep one lock per running loop. Entries die with their loop.
    _llm_locks: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
    _last_call = [0.0]
    # One provider circuit per audit run. Parallel specialist branches share
    # this controller so a terminal quota/auth failure stops new LLM calls
    # across the run while deterministic checks continue independently.
    _provider_circuits: dict[str, reliability.ProviderCircuitBreaker] = {}
    _provider_circuits_lock = __import__("threading").RLock()

    def _provider_circuit(run: str) -> reliability.ProviderCircuitBreaker:
        with _provider_circuits_lock:
            if run not in _provider_circuits:
                _provider_circuits[run] = reliability.ProviderCircuitBreaker(
                    config.AGENT_CIRCUIT_FAILURE_THRESHOLD)
            return _provider_circuits[run]

    def _persist_provider_circuit(run: str, circuit) -> dict:
        snapshot = circuit.snapshot()
        store.put(run, "meta", "provider_circuit", snapshot)
        return snapshot

    def _llm_lock() -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = _llm_locks.get(loop)
        if lock is None:
            lock = _llm_locks[loop] = asyncio.Lock()
        return lock

    async def _pace():
        """Space out LLM calls so parallel agent nodes stay under per-minute
        API rate limits (free-tier Gemini allows ~10-15 requests/minute)."""
        if offline or config.AGENT_MIN_INTERVAL <= 0:
            return
        async with _llm_lock():
            wait = config.AGENT_MIN_INTERVAL - (time.monotonic() - _last_call[0])
            if wait > 0:
                await asyncio.sleep(wait)
            _last_call[0] = time.monotonic()

    async def ask(ctx: Context, name: str, payload: dict,
                  parent_operation_id: str | None = None):
        """Run one specialist agent with bounded retry and circuit protection.

        A terminal provider quota/billing/auth fault opens the per-run circuit
        immediately. Repeated transient failures open it at the configured
        threshold. Invalid structured output is not treated as provider health
        failure. Once open, new model calls are skipped; deterministic checks
        and safe workflow fallbacks continue.
        """
        run = ctx.state.get("run_id", "")
        _check_cancel(run)
        team = _team(run)
        circuit = _provider_circuit(run) if run else None
        operation_id = uuid.uuid4().hex
        started = time.monotonic()
        input_payload = payload
        last_error = "agent produced no output"
        last_exc = None
        last_decision = None
        output_schema = getattr(team[name], "output_schema", None)
        max_attempts = max(1, int(config.AGENT_RETRIES) + 1)

        if circuit is not None and not circuit.allow_call():
            snapshot = _persist_provider_circuit(run, circuit)
            observability.emit(
                run, "provider_circuit_denied", actor_type="provider",
                actor="model_provider", status="open",
                details={"reason_code": snapshot.get("reason_code"),
                         "error_code": snapshot.get("category")},
            )
            observability.emit(
                run, "agent_skipped", actor_type="agent", actor=name,
                operation_id=operation_id,
                parent_operation_id=parent_operation_id,
                status="skipped",
                details={"reason_code": "provider_circuit_open"},
            )
            store.put(run, "agent_error", name, {
                "agent": name,
                "error": "Provider circuit is open; no new model request was sent.",
                "attempts": 0,
                "failure_category": "provider_circuit_open",
                "retryable": False,
            })
            return None

        observability.emit(
            run, "agent_started", actor_type="agent", actor=name,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            input_value=input_payload,
            details={"output_schema": getattr(output_schema, "__name__", "unknown"),
                     "max_attempts": max_attempts,
                     "mode": "offline" if offline else "live"},
        )
        for attempt in range(max_attempts):
            _check_cancel(run)
            retryable = False
            attempt_started = time.monotonic()
            if circuit is not None and not circuit.allow_call():
                _persist_provider_circuit(run, circuit)
                observability.emit(
                    run, "agent_skipped", actor_type="agent", actor=name,
                    operation_id=operation_id,
                    parent_operation_id=parent_operation_id,
                    status="skipped",
                    details={"reason_code": "provider_circuit_open"},
                )
                store.put(run, "agent_error", name, {
                    "agent": name,
                    "error": "Provider circuit opened before this agent started; no model request was sent.",
                    "attempts": 0,
                    "failure_category": "provider_circuit_open",
                    "retryable": False,
                })
                return None
            observability.emit(
                run, "agent_attempt_started", actor_type="agent", actor=name,
                operation_id=operation_id,
                parent_operation_id=parent_operation_id,
                attempt=attempt + 1,
                details={"attempt": attempt + 1,
                         "max_attempts": max_attempts},
            )
            try:
                if fault_injector is not None:
                    fault_injector.before_attempt(name, attempt + 1)
                await _pace()
                # Another parallel branch may have opened the shared circuit
                # while this call waited for the global pacing lock. Recheck
                # immediately before dispatching the provider request.
                if circuit is not None and not circuit.allow_call():
                    _persist_provider_circuit(run, circuit)
                    observability.emit(
                        run, "agent_attempt_skipped", actor_type="agent",
                        actor=name, operation_id=operation_id,
                        parent_operation_id=parent_operation_id,
                        attempt=attempt + 1, status="skipped",
                        details={"attempt": attempt + 1,
                                 "reason_code": "provider_circuit_open"},
                    )
                    observability.emit(
                        run, "agent_skipped", actor_type="agent", actor=name,
                        operation_id=operation_id,
                        parent_operation_id=parent_operation_id,
                        status="skipped",
                        details={"reason_code": "provider_circuit_open"},
                    )
                    store.put(run, "agent_error", name, {
                        "agent": name,
                        "error": "Provider circuit opened before dispatch; no model request was sent.",
                        "attempts": attempt,
                        "failure_category": "provider_circuit_open",
                        "retryable": False,
                    })
                    return None
                agent_task = asyncio.ensure_future(ctx.run_node(
                    team[name],
                    node_input=json.dumps(payload, default=str)))
                watcher = None
                if cancel_event is not None:
                    async def _watch_cancel():
                        while not cancel_event.is_set():
                            await asyncio.sleep(0.2)
                        agent_task.cancel()
                    watcher = asyncio.ensure_future(_watch_cancel())
                try:
                    out = await asyncio.wait_for(
                        agent_task, timeout=config.AGENT_TIMEOUT)
                except asyncio.CancelledError:
                    agent_task.cancel()
                    if _cancelled():
                        observability.emit(
                            run, "agent_cancelled", actor_type="agent",
                            actor=name, operation_id=operation_id,
                            parent_operation_id=parent_operation_id,
                            attempt=attempt + 1, status="cancelled",
                            duration_ms=int(
                                (time.monotonic() - attempt_started) * 1000),
                            details={"attempt": attempt + 1,
                                     "reason_code": "audit_cancelled"})
                        raise AuditCancelled(
                            f"audit {run or 'run'} cancelled by user request"
                        ) from None
                    raise
                finally:
                    if watcher is not None:
                        watcher.cancel()
                if fault_injector is not None:
                    out = fault_injector.after_attempt(name, attempt + 1, out)
                if out is not None:
                    validated = team[name].output_schema.model_validate(out).model_dump()
                    if circuit is not None:
                        circuit.record_success()
                        _persist_provider_circuit(run, circuit)
                    observability.emit(
                        run, "agent_attempt_succeeded", actor_type="agent",
                        actor=name, operation_id=operation_id,
                        parent_operation_id=parent_operation_id,
                        attempt=attempt + 1,
                        duration_ms=int((time.monotonic() - attempt_started) * 1000),
                        output_value=validated,
                        details={"attempt": attempt + 1},
                    )
                    observability.emit(
                        run, "agent_completed", actor_type="agent", actor=name,
                        operation_id=operation_id,
                        parent_operation_id=parent_operation_id,
                        status="success",
                        duration_ms=int((time.monotonic() - started) * 1000),
                        output_value=validated,
                        details={"attempt": attempt + 1,
                                 "output_schema": getattr(output_schema, "__name__", "unknown")},
                    )
                    return validated
                last_error = "agent returned no output"
                last_exc = RuntimeError(last_error)
            except AuditCancelled:
                # User-requested cancellation is not an agent failure —
                # never retry, never record it as provider degradation.
                raise
            except asyncio.TimeoutError as exc:
                last_error = f"agent timed out after {config.AGENT_TIMEOUT:.0f}s"
                last_exc = exc
            except ValidationError as exc:
                last_error = f"malformed agent output: {exc}"
                last_exc = exc
            except Exception as exc:
                cause = _unwrap_agent_error(exc)
                if isinstance(cause, ValidationError):
                    last_error = f"malformed agent output: {cause}"
                    last_exc = cause
                else:
                    last_error = str(cause) or str(exc)
                    last_exc = cause

            last_decision = reliability.classify_failure(last_exc or last_error)
            retryable = last_decision.retryable
            newly_opened = False
            circuit_snapshot = None
            if circuit is not None:
                newly_opened, circuit_snapshot = circuit.record_failure(last_decision)
                _persist_provider_circuit(run, circuit)
            if newly_opened:
                observability.emit(
                    run, "provider_circuit_open", actor_type="provider",
                    actor="model_provider", status="open", error=last_exc or last_error,
                    details={"reason_code": last_decision.reason_code,
                             "error_code": last_decision.category,
                             "failure_count": (circuit_snapshot or {}).get(
                                 "total_failures", 0)},
                )

            failed_duration = int((time.monotonic() - attempt_started) * 1000)
            will_retry = (
                retryable and attempt < max_attempts - 1
                and (circuit is None or circuit.allow_call())
            )
            observability.emit(
                run, "agent_attempt_failed", actor_type="agent", actor=name,
                operation_id=operation_id,
                parent_operation_id=parent_operation_id,
                attempt=attempt + 1, duration_ms=failed_duration,
                error=last_exc or last_error, retryable=retryable,
                status="retrying" if will_retry else "failed",
                details={"attempt": attempt + 1,
                         "max_attempts": max_attempts,
                         "retryable": retryable,
                         "error_code": last_decision.category,
                         "reason_code": last_decision.reason_code},
            )
            if not will_retry:
                break
            delay = _retry_delay(attempt, last_exc or last_error)
            observability.emit(
                run, "agent_retry", actor_type="agent", actor=name,
                operation_id=operation_id,
                parent_operation_id=parent_operation_id,
                attempt=attempt + 1, status="scheduled",
                retryable=True,
                details={"attempt": attempt + 1,
                         "delay_seconds": round(delay, 3),
                         "retry_after_seconds": last_decision.retry_after_seconds,
                         "error_code": last_decision.category},
            )
            await _interruptible_sleep(run, delay)

        if run:
            store.put(run, "agent_error", name,
                      {"agent": name, "error": last_error,
                       "attempts": attempt + 1,
                       "failure_category": (last_decision.category
                                            if last_decision else "provider_circuit_open"),
                       "retryable": bool(last_decision and last_decision.retryable),
                       "provider_circuit_open": bool(circuit and not circuit.allow_call())})
        observability.emit(
            run, "agent_failed", actor_type="agent", actor=name,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            status="failed",
            duration_ms=int((time.monotonic() - started) * 1000),
            error=last_exc or last_error,
            details={"attempt": attempt + 1,
                     "max_attempts": max_attempts,
                     "reason_code": (last_decision.reason_code
                                     if last_decision else "provider_circuit_open")},
        )
        return None

    def load_project(node_input):
        text = node_input if isinstance(node_input, str) else "".join(p.text or "" for p in node_input.parts)
        _stage_scope.set(None)
        run = uuid.uuid4().hex[:8]
        workflow_started = time.monotonic()
        store.put(run, "meta", "runtime", {
            "backend": config.build_info(),
            "mode": "offline" if offline else "live",
            "started_at": datetime.now(timezone.utc).isoformat()})
        _persist_provider_circuit(run, _provider_circuit(run))
        store.put(run, "meta", "reliability", {
            "execution_status": "in_progress", "degraded": False,
            "degradation_reasons": [],
            "note": "Execution is in progress; final quality is assigned at workflow completion."})
        if on_run_created:
            on_run_created(run)
        observability.emit(
            run, "workflow_started", actor_type="workflow", actor="fieldproof",
            details={"mode": "offline" if offline else "live"},
        )
        ingestion_op = _begin_stage(run, "ingestion")
        try:
            ingest(run, text)
            store.put(run, "meta", "offline", offline)
            _status(run, "ingestion", "ran")
            observability.emit(
                run, "stage_completed", actor_type="stage", actor="ingestion",
                operation_id=ingestion_op, status="success",
                duration_ms=int((time.monotonic() - workflow_started) * 1000),
                output_value=store.get(run, "meta", "evidence_manifest") or {},
                details={"mode": "offline" if offline else "live"},
            )
            observability.emit(run, "handoff", actor_type="handoff",
                               actor="ingestion_to_intake",
                               details={"source_stage": "ingestion",
                                        "target_stage": "intake"})
        except Exception as e:
            _status(run, "ingestion", "not_run")
            store.put(run, "meta", "ingestion_error", str(e))
            observability.emit(run, "stage_failed", actor_type="stage",
                               actor="ingestion", operation_id=ingestion_op,
                               status="failed", error=e)
            observability.emit(run, "workflow_failed", actor_type="workflow",
                               actor="fieldproof", status="failed", error=e)
            raise
        return Event(output=run, state={"run_id": run, "round": 0})

    load_project = _guard_stage(load_project)

    @node(rerun_on_resume=True)
    @_guard_stage
    async def intake(ctx: Context, node_input: str):
        run = node_input
        _check_cancel(run)
        stage_op = _begin_stage(run, "intake")
        stage_started = time.monotonic()
        pages = [{"page": p["page"], "locator": p.get("locator"), "text": p["text"]}
                 for p in records(run, "page")]
        page_docs = records(run, "page")

        def collect(out):
            """Store claims whose quotes verify against the cited source.

            Returns (kept, dropped, rejected) — rejected holds the dropped
            quotes so failures are explainable instead of silent.
            """
            kept = dropped = 0
            rejected = []
            for c in (out or {}).get("claims", []):
                # Resolve the claim to a stored page/block. PDF claims use the
                # page index; DOCX/Markdown claims resolve through
                # source_locator ("paragraph 4", "table 1 row 2",
                # "section 2"), never a fake page.
                target = None
                locator = (c.get("source_locator") or "").strip()
                if locator:
                    target = next((p for p in page_docs
                                   if p.get("locator") == locator), None)
                if target is None and c.get("page"):
                    target = store.get(run, "page", f"DOC-p{c['page']}")
                if target is None and page_docs:
                    target = page_docs[0]
                if target and _quote_in_text(c.get("quote", ""), target["text"]):
                    kept += 1
                    store.put(run, "claim", f"C{kept:02d}", {
                        **c, "claim_id": f"C{kept:02d}",
                        "evidence_id": f"DOC-p{target['page']}",
                        "source_locator": target.get("locator",
                                                     c.get("source_locator", ""))})
                else:
                    dropped += 1
                    rejected.append({
                        "quote": (c.get("quote") or "")[:200],
                        "source_locator": c.get("source_locator", ""),
                        "page": c.get("page")})
                    log.warning("Dropped a claim whose quote is not in the "
                                "cited source")
            return kept, dropped, rejected

        out = await ask(ctx, "intake", {"pages": pages}, parent_operation_id=stage_op)
        kept, dropped, rejected = collect(out)
        # If the model proposed claims but none survived verbatim validation,
        # retry once with the rejection reasons so it can fix its quotes.
        if kept == 0 and (out or {}).get("claims"):
            retry = await ask(ctx, "intake", {
                "pages": pages,
                "retry_feedback": "Every claim you proposed was rejected: its "
                    "quote was not a verbatim substring of the cited page or "
                    "block. Copy each quote character-for-character from the "
                    "source text, including punctuation.",
                "rejected_claims": rejected[:20]}, parent_operation_id=stage_op)
            if retry is not None:
                k2, d2, rej2 = collect(retry)
                rejected += rej2
                dropped += d2
                kept = k2
                # Prefer the retry's notes when it produced usable output.
                if k2 or retry.get("limitations") or retry.get("deviations"):
                    out = retry
        meta = store.get(run, "meta", "project") or {}
        notes = {**meta, "report_notes": {
            "limitations": (out or {}).get("limitations", []),
            "deviations": (out or {}).get("deviations", []),
            "claims_proposed": kept + dropped,
            "claims_rejected": rejected[:20]}}
        store.put(run, "meta", "project", notes)
        # An empty extraction is an incomplete audit, not a clean pass.
        _status(run, "intake", "ran" if kept else ("incomplete" if out is not None else "not_run"))
        _status(run, "claim_audit", "not_run" if not kept else "pending")
        if dropped:
            log.warning("intake dropped %s claim(s) that failed quote validation", dropped)
        observability.emit(
            run, "claim_extraction_result", actor_type="decision",
            actor="intake", operation_id=stage_op,
            status="success" if kept else "incomplete",
            output_value={"claims_kept": kept, "claims_dropped": dropped},
            details={"claim_count": kept, "result_count": kept,
                     "evidence_count": dropped},
        )
        observability.emit(
            run, "stage_completed", actor_type="stage", actor="intake",
            operation_id=stage_op, status="success" if kept else "partial",
            duration_ms=int((time.monotonic() - stage_started) * 1000),
            output_value={"claims_kept": kept, "claims_dropped": dropped},
            details={"claim_count": kept},
        )
        observability.emit(run, "handoff", actor_type="handoff",
                           actor="intake_to_parallel_checks",
                           details={"source_stage": "intake",
                                    "target_stage": "parallel_deterministic_checks",
                                    "claim_count": kept})
        return run

    def checker(name: str):
        async def check(ctx: Context, node_input: str):
            run = node_input
            _check_cancel(run)
            check_operation = _begin_stage(run, f"{name}_check")
            check_started = time.monotonic()
            check_error = None
            try:
                check_fn = module_for_run(run).check_functions.get(name)
                if check_fn is None:
                    raise LookupError("this survey module has no such check")
                found = check_fn(run)
                _status(run, f"{name}_check", "ran")
            except Exception as e:
                check_error = e
                log.exception("%s check failed", name)
                found = [checks.notrun(name, "NOT-RUN", name,
                                       f"The {name} check did not run: {e}")]
                _status(run, f"{name}_check", "not_run")
            rejected = 0
            for f in found:
                clean, bad = _sanitize_finding(run, f)
                if clean is not None:
                    store.put(run, "finding", f["id"], clean)
                else:
                    rejected += 1
            if rejected:
                # A check that produced invalid evidence citations is
                # incomplete — its rejected findings are not verified results.
                _status(run, f"{name}_check", "incomplete")
                store.put(run, "check_status", f"{name}_validation",
                          f"{rejected} finding(s) rejected for invalid evidence")
            check_status = ("failed" if check_error else
                            "partial" if rejected else "success")
            observability.emit(
                run, "stage_failed" if check_error else "stage_completed",
                actor_type="stage", actor=f"{name}_check",
                operation_id=check_operation, status=check_status,
                duration_ms=int((time.monotonic() - check_started) * 1000),
                output_value={"findings": len(found), "rejected": rejected},
                error=check_error,
                details={"check": name, "finding_count": len(found),
                         "result_count": len(found), "evidence_count": rejected},
            )
            observability.emit(
                run, "deterministic_check_result", actor_type="decision",
                actor=name, operation_id=check_operation, status=check_status,
                output_value={"findings": len(found), "rejected": rejected},
                details={"check": name, "finding_count": len(found),
                         "evidence_count": rejected},
            )
            if found:
                observability.emit(
                    run, "handoff", actor_type="handoff",
                    actor=f"{name}_check_to_{name}_agent",
                    parent_operation_id=check_operation,
                    details={"source_stage": f"{name}_check",
                             "target_stage": name,
                             "finding_count": len(found)},
                )
                out = await ask(ctx, name, {"findings": found,
                                            "claims": store.all_(run, "claim")},
                                parent_operation_id=check_operation)
                _status(run, f"{name}_explanation", "ran" if out else "not_run")
                if out:
                    store.put(run, "explanation", name, out)
            else:
                _status(run, f"{name}_explanation", "not_applicable")
                skipped_operation = uuid.uuid4().hex
                observability.emit(
                    run, "agent_skipped", actor_type="agent", actor=name,
                    operation_id=skipped_operation, status="skipped",
                    details={"reason_code": "no_findings"},
                )
                observability.emit(
                    run, "stage_skipped", actor_type="stage",
                    actor=f"{name}_explanation", operation_id=uuid.uuid4().hex,
                    status="skipped", details={"reason_code": "no_findings"},
                )
            observability.emit(
                run, "handoff", actor_type="handoff",
                actor=f"{name}_check_to_join", parent_operation_id=check_operation,
                details={"source_stage": f"{name}_check",
                         "target_stage": "join_checks"},
            )
            return len(found)
        return node(_guard_stage(check), name=f"check_{name}", rerun_on_resume=True)

    join = JoinNode(name="join_checks")

    @node(rerun_on_resume=True)
    @_guard_stage
    async def audit(ctx: Context, node_input):
        run, questions = ctx.state["run_id"], ctx.state.get("questions", {})
        stage_started = time.monotonic()
        claims = store.all_(run, "claim")
        failures = 0
        observability.emit(run, "handoff", actor_type="handoff",
                           actor="join_checks_to_claim_auditor",
                           details={"source_stage": "join_checks",
                                    "target_stage": "claim_audit"})
        stage_op = _begin_stage(run, "claim_audit",
                                details={"round": ctx.state.get("round", 0)})
        for cid in (questions or claims):
            _check_cancel(run)
            out = await ask(ctx, "claim_auditor", {
                "claim_id": cid, "claim": claims[cid],
                "findings": list(store.all_(run, "finding").values()),
                "reviewer_question": questions.get(cid),
                "previous": store.get(run, "verdict", cid)},
                parent_operation_id=stage_op)
            agent_succeeded = out is not None
            if out is None:
                failures += 1
                out = {"verdict": "cannot_assess",
                       "reasoning": "The auditor did not run; this claim cannot be assessed",
                       "evidence_for": [], "evidence_against": [], "missing": []}
            proposed = dict(out) if agent_succeeded else None
            v = dict(out)
            v["claim_id"] = cid
            guardrail_events: list[dict] = []
            guarded = guard(run, claims[cid], v, interventions=guardrail_events)
            # Preserve each assessment before the latest verdict is replaced
            # by a later adversarially requested revision.
            deliberation.record_assessment(
                run, cid,
                round_number=int(ctx.state.get("round", 0) or 0),
                proposed=proposed,
                guarded=guarded,
                guardrail_events=guardrail_events,
                assessment_status="success" if agent_succeeded else "agent_failed",
            )
            store.put(run, "verdict", cid, guarded)
            observability.emit(
                run, "claim_assessed", actor_type="decision", actor="claim_auditor",
                operation_id=stage_op, status=guarded.get("verdict"),
                output_value=guarded,
                details={"claim_id": cid, "verdict": guarded.get("verdict"),
                         "evidence_ids": list(dict.fromkeys(
                             (guarded.get("evidence_for") or []) +
                             (guarded.get("evidence_against") or [])))[:50],
                         "round": ctx.state.get("round", 0)},
            )
        total = len(questions or claims)
        if total == 0:
            observability.emit(run, "agent_skipped", actor_type="agent",
                               actor="claim_auditor", operation_id=uuid.uuid4().hex,
                               status="skipped", details={"reason_code": "no_claims"})
        final_status = ("not_run" if total == 0 else
                        "ran" if failures == 0 else
                        "partial" if failures < total else "not_run")
        _status(run, "claim_audit", final_status)
        observability.emit(
            run, "stage_completed" if total else "stage_skipped",
            actor_type="stage", actor="claim_audit", operation_id=stage_op,
            status=("success" if failures == 0 else "partial") if total else "skipped",
            duration_ms=int((time.monotonic() - stage_started) * 1000),
            output_value={"claims": total, "failures": failures},
            details={"claim_count": total, "result_count": total,
                     "round": ctx.state.get("round", 0),
                     "reason_code": "no_claims" if not total else ""},
        )
        observability.emit(run, "handoff", actor_type="handoff",
                           actor="claim_auditor_to_adversarial_reviewer",
                           parent_operation_id=stage_op,
                           details={"source_stage": "claim_audit",
                                    "target_stage": "adversarial_review"})
        return list(questions or claims)

    @node(rerun_on_resume=True)
    @_guard_stage
    async def review(ctx: Context, node_input: list):
        run, rounds, questions = ctx.state["run_id"], ctx.state["round"] + 1, {}
        stage_started = time.monotonic()
        claims = store.all_(run, "claim")
        failures = 0
        stage_op = _begin_stage(run, "adversarial_review",
                                details={"round": rounds})
        for cid in node_input:
            _check_cancel(run)
            verdict = store.get(run, "verdict", cid)
            out = await ask(ctx, "reviewer", {"claim_id": cid, "claim": claims[cid],
                                              "round": rounds,
                                              "verdict": {k: v for k, v in verdict.items()
                                                          if k != "reasoning"}},
                              parent_operation_id=stage_op)
            rid = f"{cid}-{rounds}"
            if out is None:
                # The reviewer failed to run: NOT a challenge. Do not send the
                # claim back through the auditor; flag it for human review.
                failures += 1
                store.put(run, "review", rid, {"claim_id": cid, "round": rounds,
                                               "result": "not_run"})
                store.put(run, "review_status", cid, "not_run")
                deliberation.record_adversarial_review(
                    run, cid, round_number=rounds, result="not_run",
                    challenge_reason="reviewer_agent_failed")
                store.put(run, "verdict", cid,
                          {**verdict, "human_review_required": True})
                observability.emit(run, "review_decision", actor_type="decision",
                                   actor="adversarial_reviewer", operation_id=stage_op,
                                   status="not_run",
                                   details={"claim_id": cid, "round": rounds,
                                            "reason_code": "reviewer_agent_failed"})
                continue
            raw_ids = list(out.get("evidence_ids") or [])
            valid, invalid, expanded = _normalize_citations(run, raw_ids)
            if invalid:
                # A challenge citing nonexistent evidence is invalid.
                store.put(run, "review", rid, {
                    "claim_id": cid, "round": rounds, "result": "invalid_evidence",
                    "invalid_ids": invalid,
                    **({"resolved_citations": expanded} if expanded else {})})
                store.put(run, "review_status", cid, "invalid")
                deliberation.record_adversarial_review(
                    run, cid, round_number=rounds, result="invalid_evidence",
                    invalid_evidence_ids=invalid,
                    challenge_reason="unknown_evidence_reference")
                store.put(run, "verdict", cid,
                          {**verdict, "human_review_required": True})
                observability.emit(run, "review_decision", actor_type="decision",
                                   actor="adversarial_reviewer", operation_id=stage_op,
                                   status="invalid_evidence",
                                   details={"claim_id": cid, "round": rounds,
                                            "reason_code": "unknown_evidence_reference"})
                continue
            if out["accept"]:
                store.put(run, "review", rid, {"claim_id": cid, "round": rounds,
                                               "result": "accepted",
                                               "evidence_ids": valid,
                                               **({"resolved_citations": expanded}
                                                  if expanded else {})})
                store.put(run, "review_status", cid, "accepted")
                deliberation.record_adversarial_review(
                    run, cid, round_number=rounds, result="accepted",
                    evidence_ids=valid)
                observability.emit(run, "review_decision", actor_type="decision",
                                   actor="adversarial_reviewer", operation_id=stage_op,
                                   status="accepted",
                                   details={"claim_id": cid, "round": rounds,
                                            "accepted": True,
                                            "evidence_ids": valid})
                continue
            challenge = {"claim_id": cid, "round": rounds,
                         "question": out.get("question", ""),
                         "evidence_ids": valid,
                         "challenge_reason": out.get("challenge_reason", ""),
                         **({"resolved_citations": expanded} if expanded else {})}
            store.put(run, "challenge", rid, challenge)
            store.put(run, "review", rid, {"claim_id": cid, "round": rounds,
                                           "result": "challenged",
                                           "question": challenge["question"],
                                           "evidence_ids": valid})
            store.put(run, "review_status", cid, "challenged")
            deliberation.record_adversarial_review(
                run, cid, round_number=rounds, result="challenged",
                question=challenge["question"],
                challenge_reason=challenge["challenge_reason"],
                evidence_ids=valid)
            observability.emit(run, "review_decision", actor_type="decision",
                               actor="adversarial_reviewer", operation_id=stage_op,
                               status="challenged",
                               details={"claim_id": cid, "round": rounds,
                                        "accepted": False,
                                        "reason_code": out.get("challenge_reason", ""),
                                        "evidence_ids": valid})
            if rounds < config.MAX_REVIEW_ROUNDS:
                questions[cid] = out.get("question", "")
            else:
                store.put(run, "verdict", cid, {**verdict, "disputed": True})
                store.put(run, "review_status", cid, "disputed")
        if not node_input:
            observability.emit(run, "agent_skipped", actor_type="agent",
                               actor="reviewer", operation_id=uuid.uuid4().hex,
                               status="skipped", details={"reason_code": "no_claims"})
        review_status = ("not_run" if not node_input else
                         "ran" if failures == 0 else "partial")
        _status(run, "adversarial_review", review_status)
        observability.emit(
            run, "stage_completed" if node_input else "stage_skipped",
            actor_type="stage", actor="adversarial_review", operation_id=stage_op,
            status=("success" if failures == 0 and not questions else "partial")
                   if node_input else "skipped",
            duration_ms=int((time.monotonic() - stage_started) * 1000),
            output_value={"reviewed": len(node_input), "failures": failures,
                          "challenges": len(questions)},
            details={"claim_count": len(node_input), "round": rounds,
                     "result_count": len(questions),
                     "reason_code": "no_claims" if not node_input else ""},
        )
        next_stage = "claim_audit" if questions else "remediation"
        observability.emit(
            run, "handoff", actor_type="handoff",
            actor="adversarial_reviewer_to_claim_auditor" if questions else "adversarial_reviewer_to_remediation",
            parent_operation_id=stage_op,
            details={"source_stage": "adversarial_review",
                     "target_stage": next_stage,
                     "reason_code": "challenge_requires_revision" if questions else "review_round_complete"},
        )
        yield Event(output=run, route="revise" if questions else "done",
                    state={"round": rounds, "questions": questions})

    @node(rerun_on_resume=True)
    @_guard_stage
    async def remediate(ctx: Context, node_input: str):
        run = node_input
        stage_started = time.monotonic()
        observability.emit(run, "handoff", actor_type="handoff",
                           actor="review_to_remediation",
                           details={"source_stage": "adversarial_review",
                                    "target_stage": "remediation"})
        stage_op = _begin_stage(run, "remediation")
        _check_cancel(run)
        problems = dict(store.all_(run, "finding"))
        for cid, v in store.all_(run, "verdict").items():
            if v["verdict"] != "supported" or v.get("disputed"):
                f = checks.finding(
                    "claim", "CLAIM-ABSENCE-LIMIT" if _is_absolute_absence(
                        store.get(run, "claim", cid) or {},
                        module_for_run(run)) else "CLAIM",
                    squash((store.get(run, "claim", cid) or {}).get("quote", cid)),
                    "critical" if v["verdict"] in ("contradicted", "not_supported") else "high",
                    f"Claim {cid} is {v['verdict'].replace('_', ' ')}",
                    _valid_ids(run, v.get("evidence_against", [])))
                previous_claim_finding = problems.get(f["id"]) or {}
                claim_ids = set(previous_claim_finding.get("claim_ids", []))
                if previous_claim_finding.get("claim_id"):
                    claim_ids.add(previous_claim_finding["claim_id"])
                claim_ids.add(cid)
                f["claim_ids"] = sorted(claim_ids)
                if len(claim_ids) == 1:
                    f["claim_id"] = cid
                store.put(run, "finding", f["id"], f)
                problems[f["id"]] = f
        valid_actions = set()
        if problems:
            today = (store.get(run, "meta", "project") or {}).get("as_of", "")
            observability.emit(run, "handoff", actor_type="handoff",
                               actor="findings_to_remediation_agent",
                               parent_operation_id=stage_op,
                               details={"source_stage": "findings",
                                        "target_stage": "remediation",
                                        "finding_count": len(problems)})
            out = await ask(ctx, "remediation", {"today": today,
                                                 "findings": list(problems.values())},
                            parent_operation_id=stage_op)
            _status(run, "remediation", "ran" if out else "not_run")
            actions = {}
            for a in (out or {}).get("actions", []):
                fid = a.get("finding_id")
                if fid not in problems:
                    log.warning("remediation invented action for unknown finding %s", fid)
                    continue
                if a.get("type") not in ACTION_TYPES or not (a.get("closing_test") or "").strip():
                    log.warning("remediation action for %s failed validation", fid)
                    continue
                # Normalise priority and dependencies; a completed action must
                # say so explicitly, everything else is only proposed.
                a = dict(a)
                if a.get("priority") not in ACTION_PRIORITIES:
                    a["priority"] = problems[fid]["severity"]
                a["depends_on"] = [d for d in (a.get("depends_on") or [])
                                   if d in problems and d != fid]
                # The model can propose remediation but cannot certify that
                # anyone has carried it out — generated actions always start
                # as proposed; human progress is tracked separately.
                a["status"] = "proposed"
                actions[fid] = a
                valid_actions.add(fid)
            # Break dependency cycles: drop dependency edges until the graph
            # over finding IDs is acyclic.
            deps = {fid: set(a.get("depends_on") or []) for fid, a in actions.items()}
            changed = True
            while changed:
                changed = False
                for fid in list(deps):
                    seen_path, stack = set(), [fid]
                    while stack:
                        node_id = stack.pop()
                        for d in deps.get(node_id, ()):
                            if d == fid:
                                deps[node_id].discard(d)
                                changed = True
                            elif d not in seen_path:
                                seen_path.add(d)
                                stack.append(d)
            for fid, a in actions.items():
                a["depends_on"] = sorted(deps.get(fid, ()))
            for fid, f in problems.items():  # no finding may be left without an action
                store.put(run, "action", fid, actions.get(fid) or {
                    "finding_id": fid, "priority": f["severity"], "type": "expert_review",
                    "description": f"Ecologist to review: {f['message']}",
                    "depends_on": [], "earliest_date": "",
                    "closing_test": "Re-audit shows the finding resolved.",
                    "status": "proposed"})
        else:
            _status(run, "remediation", "not_applicable")
            observability.emit(run, "agent_skipped", actor_type="agent",
                               actor="remediation", operation_id=uuid.uuid4().hex,
                               status="skipped", details={"reason_code": "no_findings"})
        action_count = len(store.all_(run, "action"))
        observability.emit(
            run, "remediation_plan_saved", actor_type="decision",
            actor="remediation", operation_id=stage_op,
            status="success" if not problems or action_count else "partial",
            output_value={"findings": len(problems), "actions": action_count},
            details={"finding_count": len(problems), "result_count": action_count},
        )
        observability.emit(
            run, "stage_completed", actor_type="stage", actor="remediation",
            operation_id=stage_op,
            status=("not_applicable" if not problems else
                    "success" if action_count else "partial"),
            duration_ms=int((time.monotonic() - stage_started) * 1000),
            output_value={"findings": len(problems), "actions": action_count},
            details={"finding_count": len(problems), "result_count": action_count},
        )
        observability.emit(run, "handoff", actor_type="handoff",
                           actor="remediation_to_human_approval",
                           parent_operation_id=stage_op,
                           details={"source_stage": "remediation",
                                    "target_stage": "human_review"})
        return run

    async def approval(ctx: Context, node_input: str):
        run, iid = node_input, f"approval-{node_input}"
        _check_cancel(run)
        quality = reliability.assess_run_quality(run, store)
        store.put(run, "meta", "reliability", quality)
        runtime = store.get(run, "meta", "runtime") or {}
        runtime["execution_status"] = quality["execution_status"]
        store.put(run, "meta", "runtime", runtime)
        critical = [f for f in store.all_(run, "finding").values() if f["severity"] == "critical"]
        disputed = [cid for cid, v in store.all_(run, "verdict").items() if v.get("disputed")]
        needs_human = [cid for cid, v in store.all_(run, "verdict").items()
                       if v.get("human_review_required")]
        pending_note = (f"{len(critical)} critical finding(s), {len(disputed)} disputed "
                        f"claim(s), {len(needs_human)} claim(s) awaiting human "
                        "review remain open. " if critical or disputed or needs_human
                        else "")
        if quality["degraded"]:
            pending_note += (
                "IMPORTANT: execution is PARTIAL. One or more required provider/AI "
                "stages did not complete. This run cannot be approved as a complete "
                "assessment; restore the provider and start a new audit. "
            )
        if iid not in ctx.resume_inputs:
            approval_op = _begin_stage(run, "approval",
                                       status="awaiting_approval")
            observability.emit(run, "human_approval_requested", actor_type="human",
                               actor="reviewer", operation_id=approval_op,
                               status="awaiting_approval",
                               output_value={"critical_findings": len(critical),
                                             "disputed_claims": len(disputed),
                                             "human_review_required": len(needs_human)},
                               details={"finding_count": len(critical),
                                        "claim_count": len(disputed) + len(needs_human)})
            yield RequestInput(
                interrupt_id=iid,
                message=f"{pending_note}Draft report: {report.build(run)}\n\n"
                        "Reply with JSON: {\"decision\": \"approve\" or \"reject\", "
                        "\"reviewer\": \"name\", \"comment\": \"...\", "
                        "\"acknowledge\": true} — acknowledging this is an evidence "
                        "review, not a scientific certification.")
            return
        reply = ctx.resume_inputs[iid]
        if isinstance(reply, dict) and "result" in reply:
            reply = reply["result"]
        if isinstance(reply, str):
            try:
                reply = json.loads(reply)
            except ValueError:
                reply = {"decision": reply}
        reply = reply if isinstance(reply, dict) else {}
        reviewer = str(reply.get("reviewer", "")).strip()
        decision = str(reply.get("decision", "")).strip().lower()
        ack = bool(reply.get("acknowledge"))
        # Approval requires a named reviewer and the evidence-review acknowledgement.
        quality = reliability.assess_run_quality(run, store)
        if decision == "approve" and quality["degraded"]:
            decision = "reject"
            reviewer_note = (
                "approval refused: this run is incomplete because one or more "
                "required AI/provider stages failed. Restore the provider and "
                "start a new audit; incomplete execution cannot be approved."
            )
        elif decision == "approve" and (not reviewer or not ack):
            decision, reviewer_note = "reject", \
                "approval refused: reviewer name and evidence-review acknowledgement required"
        else:
            reviewer_note = ""
        if decision not in ("approve", "reject"):
            decision = "reject"
        record = {**reply, "decision": decision, "reviewer": reviewer,
                  "timestamp": datetime.now(timezone.utc).isoformat(),
                  "evidence_review_acknowledged": ack, "note": reviewer_note}
        store.put(run, "meta", "approval", record)
        approval_op = next((event.get("operation_id")
                            for event in reversed(list(store.all_(run, "execution_event").values()))
                            if event.get("event_type") == "human_approval_requested"), None) or uuid.uuid4().hex
        _stage_scope.set({"run": run, "actor": "approval",
                          "operation_id": approval_op,
                          "started": time.monotonic()})
        observability.emit(
            run, "human_approval_recorded", actor_type="human", actor=reviewer or "reviewer",
            operation_id=approval_op, status=decision,
            output_value={"decision": decision, "acknowledged": ack},
            details={"status": decision, "actor_id": reply.get("actor_id"),
                     "actor_role": reply.get("actor_role"),
                     "reason_code": "self_approval_exception" if reply.get("self_approval_exception") else "reviewer_decision"},
        )
        observability.emit(
            run, "stage_completed", actor_type="stage", actor="approval",
            operation_id=approval_op, status=decision,
            output_value={"decision": decision},
        )
        _status(run, "approval", "ran")
        store.put(run, "done", "done",
                  {"project": (store.get(run, "meta", "project") or {})["folder"],
                   "decision": decision, "reviewer": reviewer})
        runtime = store.get(run, "meta", "runtime") or {}
        runtime["finished_at"] = datetime.now(timezone.utc).isoformat()
        store.put(run, "meta", "runtime", runtime)
        quality = reliability.assess_run_quality(run, store)
        runtime["execution_status"] = quality["execution_status"]
        store.put(run, "meta", "runtime", runtime)
        store.put(run, "meta", "reliability", quality)
        observability.emit(run, "workflow_completed", actor_type="workflow",
                           actor="fieldproof",
                           status=quality["execution_status"],
                           details={"status": decision,
                                    "execution_status": quality["execution_status"],
                                    "degraded": quality["degraded"]})
        yield Event(output={"run_id": run, "decision": decision,
                            "execution_status": quality["execution_status"],
                            "reliability": quality,
                            "report": report.build(run)})

    approve = node(_guard_stage(approval), name="human_review", rerun_on_resume=True)
    check_nodes = tuple(checker(n) for n in checks.CHECKS)
    return Workflow(name="fieldproof", edges=[
        (START, load_project, intake, check_nodes, join, audit, review),
        (review, {"revise": audit, "done": remediate}),
        (remediate, approve),
    ])
