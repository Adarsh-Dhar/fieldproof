"""Read-only tools for agents. No tool writes, sends or executes anything."""
import json
import urllib.parse
import urllib.request

from google.adk.tools import ToolContext

from . import checks, config, store
from .ingest import records


def _run(ctx: ToolContext) -> str:
    return ctx.state["run_id"]


def get_evidence(evidence_ids: list[str], tool_context: ToolContext) -> dict:
    """Return the evidence records with these IDs. Unknown IDs return null."""
    run = _run(tool_context)
    return {i: store.lookup(run, i) for i in evidence_ids[:30]}


def query_observations(species_contains: str, tool_context: ToolContext) -> list[dict]:
    """Return observations matching a species name, record ID or survey ID.

    Species are stored as scientific names, so generic queries such as "bat",
    "bats" or "" return every observation rather than an empty misleading set.
    """
    q = (species_contains or "").strip().lower()
    obs = records(_run(tool_context), "observation")
    if not q or q in {"bat", "bats", "chiroptera", "all", "any", "*"}:
        return obs[:100]
    return [o for o in obs
            if q in (o.get("species") or "").lower()
            or q in (o.get("id") or "").lower()
            or q in (o.get("survey_id") or "").lower()][:100]


def list_survey_visits(tool_context: ToolContext) -> list[dict]:
    """Return every survey visit with its dates, activity times, method and weather."""
    return records(_run(tool_context), "survey")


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


def get_findings(tool_context: ToolContext) -> list[dict]:
    """Return all findings produced by the checks in this run."""
    return list(store.all_(_run(tool_context), "finding").values())


def get_rule(rule_id: str) -> dict:
    """Return the rulebook entry for a rule ID, including its source reference."""
    return checks.get_rule(rule_id)


def next_survey_window(today: str) -> dict:
    """Disabled: FieldProof has no ecologist-verified seasonal rulebook, so it
    cannot compute a defensible survey window. The ecologist must advise."""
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


def match_taxon(scientific_name: str) -> dict:
    """Check a scientific name against the GBIF taxonomy (supplementary only:
    a taxonomy match never proves a field identification)."""
    return _gbif("species/match", {"name": scientific_name})


def get_public_records(species: str, lat: float, lon: float) -> dict:
    """Public GBIF records near a point. Context only: never proof of presence or absence on site."""
    return _gbif("occurrence/search", {"scientificName": species, "limit": 20,
                                       "decimalLatitude": f"{lat - .1},{lat + .1}",
                                       "decimalLongitude": f"{lon - .1},{lon + .1}"})


READ = [get_evidence, query_observations, list_survey_visits, search_project_text]
