"""Read-only tools for agents. No tool writes, sends or executes anything.

Registered tools are wrapped with privacy-conscious execution telemetry.
Tool arguments/results are hashed and reduced to structural counts; raw source
text, observations and coordinates are never copied into the observability log.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
import uuid
from functools import wraps
from typing import Callable

from google.adk.tools import ToolContext

from . import config, observability, store
from .ingest import records
from .surveys.registry import DEFAULT_ID, module_for_run
from .surveys.rulebooks import find_rule


def _run(ctx: ToolContext) -> str:
    return ctx.state["run_id"]


def observed_tool(fn: Callable) -> Callable:
    """Instrument a synchronous ADK tool while preserving its signature."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        context = kwargs.get("tool_context")
        if context is None:
            context = next((arg for arg in args if isinstance(arg, ToolContext)), None)
        run_id = ""
        if context is not None:
            try:
                run_id = str(context.state.get("run_id") or "")
            except Exception:
                run_id = ""
        if not run_id:
            return fn(*args, **kwargs)

        operation_id = uuid.uuid4().hex
        started = time.monotonic()
        # ADK 2.x exposes the invocation context publicly; fall back to the
        # private attribute for older versions so parent correlation degrades
        # gracefully instead of breaking the tool call.
        invocation_context = None
        get_ctx = getattr(context, "get_invocation_context", None)
        if callable(get_ctx):
            try:
                invocation_context = get_ctx()
            except Exception:
                invocation_context = None
        if invocation_context is None:
            invocation_context = getattr(context, "_invocation_context", None)
        invocation_id = (getattr(invocation_context, "invocation_id", None)
                         or getattr(context, "invocation_id", None))
        function_call_id = getattr(context, "function_call_id", None)
        active_agent = getattr(invocation_context, "agent", None)
        agent_name = (getattr(context, "agent_name", None)
                      or getattr(active_agent, "name", None)
                      or getattr(active_agent, "canonical_name", None))
        parent_operation_id = observability.active_agent_operation(run_id, agent_name)
        safe_details = {
            "tool_name": fn.__name__,
            "invocation_id": invocation_id,
            "function_call_id": function_call_id,
            "agent_name": agent_name,
        }
        # Exclude the injected ToolContext from the digest input.
        input_args = {
            "args": [arg for arg in args if not isinstance(arg, ToolContext)],
            "kwargs": {key: value for key, value in kwargs.items()
                        if key != "tool_context"},
        }
        observability.emit(
            run_id, "tool_started", actor_type="tool", actor=fn.__name__,
            operation_id=operation_id, parent_operation_id=parent_operation_id,
            input_value=input_args, details=safe_details,
        )
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            observability.emit(
                run_id, "tool_failed", actor_type="tool", actor=fn.__name__,
                operation_id=operation_id, parent_operation_id=parent_operation_id,
                duration_ms=int((time.monotonic() - started) * 1000),
                input_value=input_args, error=exc,
                details={**safe_details, "status": "failed"},
            )
            raise
        observability.emit(
            run_id, "tool_completed", actor_type="tool", actor=fn.__name__,
            operation_id=operation_id, parent_operation_id=parent_operation_id,
            duration_ms=int((time.monotonic() - started) * 1000),
            input_value=input_args, output_value=result,
            details={**safe_details, "status": "success"},
        )
        return result
    return wrapped


@observed_tool
def get_evidence(evidence_ids: list[str], tool_context: ToolContext) -> dict:
    """Return the evidence records with these IDs. Unknown IDs return null."""
    run = _run(tool_context)
    return {i: store.lookup(run, i) for i in evidence_ids[:30]}


@observed_tool
def query_observations(species_contains: str, tool_context: ToolContext) -> list[dict]:
    """Return observations matching a species name, record ID or survey ID.

    Species are stored as scientific names, so generic queries such as "bat",
    "bats" or "" return every observation rather than an empty misleading set.
    """
    q = (species_contains or "").strip().lower()
    obs = records(_run(tool_context), "observation")
    generic = module_for_run(_run(tool_context)).generic_query_terms
    if not q or q in generic | {"all", "any", "*"}:
        return obs[:100]
    return [o for o in obs
            if q in (o.get("species") or "").lower()
            or q in (o.get("id") or "").lower()
            or q in (o.get("survey_id") or "").lower()][:100]


@observed_tool
def list_survey_visits(tool_context: ToolContext) -> list[dict]:
    """Return every survey visit with its dates, activity times, method and weather."""
    return records(_run(tool_context), "survey")


@observed_tool
def list_module_records(kind: str, tool_context: ToolContext) -> list[dict]:
    """Return records of one kind for this survey module (for example pond,
    sample, lab_result, refuge or refuge_check)."""
    run = _run(tool_context)
    if kind not in module_for_run(run).record_kinds:
        return []
    return records(run, kind)[:200]


@observed_tool
def search_project_text(query: str, tool_context: ToolContext) -> list[dict]:
    """Search report pages/blocks for a phrase and return matching passages."""
    hits = []
    for p in records(_run(tool_context), "page"):
        text = p["text"]
        start = 0
        q = query.lower()
        while query and (at := text.lower().find(q, start)) >= 0:
            hits.append({"evidence_id": f"DOC-p{p['page']}", "locator": p.get("locator"),
                         "passage": text[max(0, at - 200):at + 300]})
            start = at + len(query)
            if len(hits) >= 20:
                return hits
    return hits


@observed_tool
def get_findings(tool_context: ToolContext) -> list[dict]:
    """Return all findings produced by the checks in this run."""
    return list(store.all_(_run(tool_context), "finding").values())


@observed_tool
def get_rule(rule_id: str, tool_context: ToolContext = None) -> dict:
    """Return the rulebook entry for a rule ID, including its source reference."""
    run = _run(tool_context) if tool_context is not None else ""
    return find_rule(module_for_run(run).id if run else DEFAULT_ID, rule_id)


def next_survey_window(today: str, tool_context: ToolContext = None) -> dict:
    """Disabled: no ecologist-verified seasonal rulebook is available."""
    return {"unavailable": "No verified seasonal rulebook; the ecologist must "
                          "advise on the appropriate survey window."}


def _gbif(path: str, params: dict) -> dict:
    if not config.USE_GBIF:
        return {"unavailable": "Public lookup is switched off"}
    try:
        url = f"https://api.gbif.org/v1/{path}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        return {"unavailable": str(e)}


@observed_tool
def match_taxon(scientific_name: str, tool_context: ToolContext = None) -> dict:
    """Check a scientific name against GBIF; a match never proves field identity."""
    return _gbif("species/match", {"name": scientific_name})


@observed_tool
def get_public_records(species: str, lat: float, lon: float,
                       tool_context: ToolContext = None) -> dict:
    """GBIF context only: never proof of presence or absence on site."""
    return _gbif("occurrence/search", {"scientificName": species, "limit": 20,
                                       "decimalLatitude": f"{lat - .1},{lat + .1}",
                                       "decimalLongitude": f"{lon - .1},{lon + .1}"})


@observed_tool
def query_reference_records(scientific_name: str = "",
                             source_id: str = "",
                             limit: int = 20,
                             tool_context: ToolContext = None) -> dict:
    """Query FieldProof's imported external biodiversity reference datasets.

    Read-only local lookup scoped to this project's location. Results are
    third-party context — never proof of presence or absence on site, and
    never project survey evidence. Check each record's licence_class before
    relying on it."""
    from .biodiversity import service as biodiversity
    return biodiversity.query_for_agent(_run(tool_context),
                                       scientific_name=scientific_name,
                                       source_id=source_id, limit=limit)


READ = [get_evidence, query_observations, list_survey_visits, search_project_text]
