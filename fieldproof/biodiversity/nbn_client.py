"""Live NBN Atlas occurrence search client (read-only, no persistence).

Wraps https://records-ws.nbnatlas.org/occurrences/search with bounded
pagination, timeouts and licence passthrough. Results are external context
only — they are never written into project evidence or the reference DB.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .. import config

BASE = "https://records-ws.nbnatlas.org/occurrences/search"
PAGE_SIZE = 100
# Bound live lookups: at most ~3 pages of 100 per call and never more than
# the configured per-query record cap.
MAX_PAGES = 3

DISCLAIMER = (
    "NBN Atlas results are third-party records retrieved live. They are "
    "context only — never project survey evidence. Review each record's "
    "licence, verification status and coordinate precision before reuse."
)


def _first(*vals):
    for v in vals:
        if v is not None and v != "":
            return v
    return ""


def _fetch_page(params: dict, timeout: float) -> dict:
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "FieldProof/2.x (biodiversity reference lookup)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def search(lat: float, lon: float, radius_km: float, scientific_name: str = "",
           event_date_from: str = "", event_date_to: str = "",
           limit: int = 50, timeout: float | None = None) -> dict:
    """Search NBN Atlas occurrences near a point.

    Returns {"records": [...], "count": n, "truncated": bool,
             "disclaimer": str, "retrieved_at": iso}. Raises on transport
    failure — callers convert to a 502-style error.
    """
    timeout = timeout if timeout is not None else config.NBN_TIMEOUT_SECONDS
    limit = min(int(limit or 50), config.NBN_MAX_RECORDS_PER_QUERY, MAX_PAGES * PAGE_SIZE)
    records, offset, total = [], 0, None
    while len(records) < limit and offset < MAX_PAGES * PAGE_SIZE:
        params = {
            "lat": lat, "lon": lon, "radius": radius_km,
            "page": offset // PAGE_SIZE + 1, "pageSize": PAGE_SIZE,
        }
        if scientific_name.strip():
            params["taxon_name"] = scientific_name.strip()
        if event_date_from:
            params["date_from"] = event_date_from[:10]
        if event_date_to:
            params["date_to"] = event_date_to[:10]
        payload = _fetch_page(params, timeout)
        if total is None:
            total = payload.get("total")
        items = payload.get("results") or payload.get("items") or []
        if not items:
            break
        for item in items:
            records.append({
                "record_id": f"nbn:{_first(item.get('key'), item.get('uri'), item.get('id'))}",
                "source_record_id": _first(item.get("key"), item.get("uri"), item.get("id")),
                "source_id": "nbn_atlas_live",
                "source_provider": "NBN Atlas",
                "dataset_title": _first(item.get("datasetTitle"), item.get("dataset")),
                "scientific_name": _first(item.get("scientificName"), item.get("scientific_name")),
                "common_name": _first(item.get("vernacularName"), item.get("common_name")),
                "event_date": _first(item.get("eventDate"), item.get("event_date")),
                "latitude": _first(item.get("decimalLatitude"), item.get("latitude")),
                "longitude": _first(item.get("decimalLongitude"), item.get("longitude")),
                "coordinate_uncertainty_m": _first(
                    item.get("coordinateUncertaintyInMeters"),
                    item.get("coordinate_uncertainty")),
                "occurrence_status": _first(item.get("occurrenceStatus"), item.get("occurrence_status")),
                "basis_of_record": _first(item.get("basisOfRecord"), item.get("basis_of_record")),
                "licence": _first(item.get("license"), item.get("licence")),
                "attribution": _first(item.get("datasetTitle"), item.get("dataset")),
                "dataset_url": _first(item.get("datasetUrl"), item.get("dataset_url")),
                "record_url": _first(item.get("uri"), item.get("url")),
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "not_project_survey_evidence": True,
                "is_preview_record": False,
                "live_api": True,
            })
            if len(records) >= limit:
                break
        offset += len(items)
        if len(items) < PAGE_SIZE:
            break
    return {
        "records": records[:limit],
        "count": min(len(records), limit),
        "total_reported": total,
        "truncated": bool(total is not None and total > len(records)),
        "disclaimer": DISCLAIMER,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
