"""Service facade for external biodiversity reference data.

Used by the REST API, the audit-run snapshot and the read-only agent tool.
Everything here treats reference records as external context: they are
never merged into project observations and never count as survey evidence.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .. import config, store
from . import db, licensing, nbn_client, privacy, repository

SNAPSHOT_KIND = "external_reference_context"
DEFAULT_SNAPSHOT_RADIUS_KM = 5.0
SNAPSHOT_RECORD_CAP = 200
SNAPSHOT_SPECIES_CAP = 25


def status() -> dict:
    db.seed_if_needed()
    out = repository.status()
    out["nbn_enabled"] = bool(config.NBN_ENABLED)
    return out


def _require_available() -> None:
    if not repository.status()["available"]:
        raise FileNotFoundError(
            "biodiversity reference database unavailable")


def datasets() -> list[dict]:
    db.seed_if_needed()
    _require_available()
    return repository.datasets()


def query(q: dict) -> dict:
    if not repository.status()["available"]:
        return {"records": [], "count": 0, "total": 0,
                "error": "reference database unavailable"}
    return repository.query(q)


def get(record_id: str) -> dict | None:
    _require_available()
    return repository.get(record_id)


def raw_properties(record_id: str) -> dict | None:
    _require_available()
    return repository.raw_properties(record_id)


def create_link(link: dict, created_by: str = "") -> dict:
    _require_available()
    if repository.get(link.get("record_id", "")) is None:
        raise KeyError(f"unknown reference record: {link.get('record_id')}")
    return repository.create_link(link, created_by=created_by)


def links(**filters) -> list[dict]:
    if not repository.status()["available"]:
        return []
    return repository.links(**filters)


def export(q: dict, commercial_use: bool = False) -> tuple[list[str], list[list]]:
    _require_available()
    return repository.export_rows(q, commercial_use=commercial_use)


def record_permission_decision(decision: dict) -> dict:
    """Validate the referenced provider source and record."""

    source_id = decision.get("source_id")
    record_id = decision.get("record_id")

    source = db.source_by_id(source_id)

    if source is None:
        raise KeyError(
            f"unknown reference source: {source_id}"
        )

    if record_id not in (None, "*"):
        _require_available()
        record = repository.get(record_id)

        if record is None:
            raise KeyError(
                f"unknown reference record: {record_id}"
            )

        if record.get("source_id") != source_id:
            raise ValueError(
                "The record does not belong to the specified source."
            )

    if decision.get("decision") == "grant" and record_id is None:
        raise ValueError(
            "Commercial grants require a specific record ID "
            "or an explicit source-wide '*' grant."
        )

    return licensing.record_permission_decision(decision)


def permission_decisions(source_id: str = "", record_id: str = "",
                         scope: str = "") -> list[dict]:
    """Recorded provider permission decisions, oldest first."""
    out = licensing.permission_decisions()
    if source_id:
        out = [d for d in out if d.get("source_id") == source_id]
    if record_id:
        out = [d for d in out if d.get("record_id") == record_id]
    if scope:
        wanted = scope.strip().lower()
        out = [
            d for d in out
            if str(d.get("scope") or "").strip().lower() == wanted
        ]
    return out


def nbn_search(body: dict) -> dict:
    """Live NBN Atlas lookup. Never persisted; always carries the disclaimer.

    Gated by FIELDPROOF_NBN_ENABLED and bounded by the configured radius and
    record caps — live lookups are operator opt-in, not ambient behaviour.
    """
    if not config.NBN_ENABLED:
        raise PermissionError(
            "NBN Atlas live lookup is disabled (FIELDPROOF_NBN_ENABLED=0)")
    radius = float(body.get("radius_km")
                   or config.REFERENCE_DEFAULT_RADIUS_KM)
    if not (0 < radius <= config.REFERENCE_MAX_RADIUS_KM):
        raise ValueError(
            f"radius_km must be in (0, {config.REFERENCE_MAX_RADIUS_KM}]")
    return nbn_client.search(
        lat=float(body["lat"]), lon=float(body["lon"]),
        radius_km=radius,
        scientific_name=body.get("scientific_name", ""),
        event_date_from=body.get("event_date_from", ""),
        event_date_to=body.get("event_date_to", ""),
        limit=int(body.get("limit") or 50))


# ------------------------------------------------------- audit-run context --

def _observed_species(run: str) -> list[str]:
    """Distinct species names from the run's observation records."""
    names = set()
    for obs in store.all_(run, "observation").values():
        name = (obs.get("species") or "").strip()
        if name:
            names.add(name)
    return sorted(names)[:SNAPSHOT_SPECIES_CAP]


def _project_centre(run: str) -> tuple[float, float] | None:
    meta = store.get(run, "meta", "project") or {}
    try:
        lat, lon = float(meta["lat"]), float(meta["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def _db_fingerprint() -> dict:
    if db.provider() == "turso":
        return {
            "provider": "turso",
            "db_path": db.remote_label(),
            "remote": True,
            "configured": db.remote_configured(),
            "sha256": "",
            "bytes": 0,
        }
    path = db.effective_db_path()
    info = {"provider": "local", "path": str(path), "sha256": "", "bytes": 0}
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        info["sha256"] = h.hexdigest()
        info["bytes"] = path.stat().st_size
    except OSError:
        pass
    return info


def build_run_context(run: str) -> dict:
    """Snapshot the external reference context relevant to an audit run.

    Captures dataset versions (DB fingerprint + dataset IDs), the filters
    used, spatial/temporal scope and the selected record IDs. Stored under
    meta kind `external_reference_context`; safe to call when the reference
    DB is absent — it records an 'unavailable' snapshot instead of failing.
    """
    centre = _project_centre(run)
    species = _observed_species(run)
    snapshot = {
        "kind": SNAPSHOT_KIND,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "db": _db_fingerprint(),
        "project_centre": ({"lat": centre[0], "lon": centre[1]}
                           if centre else None),
        "species_queried": species,
        "filters": {
            "radius_km": DEFAULT_SNAPSHOT_RADIUS_KM if centre else None,
            "record_cap": SNAPSHOT_RECORD_CAP,
            "species_cap": SNAPSHOT_SPECIES_CAP,
        },
        "datasets_used": [],
        "external_context_ids": [],
        "records_matched": 0,
        "status": "unavailable",
        "limitations": [
            "External reference records are third-party context, never "
            "project survey evidence.",
            "Absence of a matching reference record is not evidence of "
            "absence on site.",
            "Review each dataset's licence, verification status and "
            "coordinate precision before reuse.",
        ],
    }
    if not repository.status()["available"] or centre is None:
        snapshot["limitations"].append(
            "Reference database unavailable or project centre missing; "
            "no external context was captured.")
        return snapshot

    record_ids, dataset_ids = [], set()
    per_species = {}
    for name in species:
        result = repository.query({
            "scientific_name": name, "scientific_name_exact": True,
            "lat": centre[0], "lon": centre[1],
            "radius_km": DEFAULT_SNAPSHOT_RADIUS_KM,
            "limit": SNAPSHOT_RECORD_CAP,
        })
        matched = result.get("records", [])
        per_species[name] = len(matched)
        for rec in matched:
            if rec["record_id"] not in record_ids:
                record_ids.append(rec["record_id"])
            dataset_ids.add(rec.get("source_id"))
            if len(record_ids) >= SNAPSHOT_RECORD_CAP:
                break
        if len(record_ids) >= SNAPSHOT_RECORD_CAP:
            break

    snapshot.update({
        "status": "captured",
        "species_match_counts": per_species,
        "external_context_ids": record_ids[:SNAPSHOT_RECORD_CAP],
        "datasets_used": sorted(d for d in dataset_ids if d),
        "records_matched": len(record_ids),
    })
    return snapshot


def attach_run_context(run: str) -> dict:
    """Build and store the snapshot for a run; returns the snapshot."""
    snapshot = build_run_context(run)
    store.put(run, "meta", SNAPSHOT_KIND, snapshot)
    return snapshot


def run_context(run: str) -> dict | None:
    return store.get(run, "meta", SNAPSHOT_KIND)


# ---------------------------------------------------------- agent tool ------

def query_for_agent(run: str, scientific_name: str = "",
                    source_id: str = "", limit: int = 20) -> dict:
    """Read-only reference query scoped to the run's project centre.

    Returns external context with licence classes; the agent must treat it
    as corroborating context, never as survey evidence.
    """
    centre = _project_centre(run)
    q = {"scientific_name": scientific_name, "source_id": source_id,
         "limit": min(int(limit or 20), 50)}
    if centre:
        q.update({"lat": centre[0], "lon": centre[1],
                  "radius_km": DEFAULT_SNAPSHOT_RADIUS_KM})
    result = query(q)
    # The agent receives the minimum context needed for ecological
    # reasoning: precise third-party coordinates are stripped unless the
    # records are already coarse — provider terms and user permissions
    # do not establish a licence to process exact locations.
    records = [privacy.sanitize_record(r, allow_precise=False)
               for r in result.get("records") or []]
    return {
        "external_reference_context": True,
        "not_project_survey_evidence": True,
        "disclaimer": "Third-party reference records only; never proof of "
                      "presence or absence on site.",
        "records": records,
        "count": len(records),
        "total": result.get("total"),
    }
