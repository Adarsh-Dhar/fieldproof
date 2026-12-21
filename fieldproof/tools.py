"""Read-only tools for agents. No tool writes, sends or executes anything."""
import json
import urllib.parse
import urllib.request
from calendar import monthrange
from datetime import date

from google.adk.tools import ToolContext

from . import checks, config, store
from .ingest import records


def _run(ctx: ToolContext) -> str:
    return ctx.state["run_id"]


def get_evidence(evidence_ids: list[str], tool_context: ToolContext) -> dict:
    """Return the evidence records with these IDs. Unknown IDs return null."""
    return {i: store.get(_run(tool_context), "evidence", i) for i in evidence_ids[:30]}


def query_observations(species_contains: str, tool_context: ToolContext) -> list[dict]:
    """Return observations whose species name contains the text. Empty text returns all."""
    q = species_contains.lower()
    return [o for o in records(_run(tool_context), "observation") if q in o["species"].lower()][:100]


def list_survey_visits(tool_context: ToolContext) -> list[dict]:
    """Return every survey visit with its date, effort, method and weather."""
    return records(_run(tool_context), "survey")


def search_project_text(query: str, tool_context: ToolContext) -> list[dict]:
    """Search report pages for a phrase and return matching passages with page numbers."""
    hits = []
    for p in records(_run(tool_context), "page"):
        at = p["text"].lower().find(query.lower())
        if query and at >= 0:
            hits.append({"evidence_id": f"DOC-p{p['page']}", "passage": p["text"][max(0, at - 200):at + 300]})
    return hits


def get_findings(tool_context: ToolContext) -> list[dict]:
    """Return all findings produced by the checks in this run."""
    return list(store.all_(_run(tool_context), "finding").values())


def get_rule(rule_id: str) -> dict:
    """Return the rulebook entry for a rule ID."""
    return checks.rules().get(rule_id, {"error": "unknown rule"})


def next_survey_window(today: str) -> dict:
    """Given an ISO date, return the next date range in which visits are allowed."""
    d = date.fromisoformat(today)
    lo, hi = checks.rules()["TIM-WINDOW"]["value"]
    year = d.year + (d.month > hi)
    start = max(d, date(year, lo, 1))
    end = date(year, hi, monthrange(year, hi)[1])
    return {"from": start.isoformat(), "to": end.isoformat()}


def _gbif(path: str, params: dict) -> dict:
    if not config.USE_GBIF:
        return {"unavailable": "Public lookup is switched off"}
    try:
        url = f"https://api.gbif.org/v1/{path}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        return {"unavailable": str(e)}


def match_taxon(scientific_name: str) -> dict:
    """Check a scientific name against the GBIF taxonomy."""
    return _gbif("species/match", {"name": scientific_name})


def get_public_records(species: str, lat: float, lon: float) -> dict:
    """Public GBIF records near a point. Context only: never proof of presence or absence on site."""
    return _gbif("occurrence/search", {"scientificName": species, "limit": 20,
                                       "decimalLatitude": f"{lat - .1},{lat + .1}",
                                       "decimalLongitude": f"{lon - .1},{lon + .1}"})


READ = [get_evidence, query_observations, list_survey_visits, search_project_text]
