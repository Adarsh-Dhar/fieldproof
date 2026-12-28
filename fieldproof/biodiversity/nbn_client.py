"""Live NBN Atlas occurrence search client (read-only, no persistence).

Wraps https://records-ws.nbnatlas.org/occurrences/search with bounded
offset pagination, timeouts and licence passthrough. Results are external
context only — they are never written into project evidence or the
reference DB.
"""
from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .. import config

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = None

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


def _event_date(value):
    """NBN returns eventDate as epoch milliseconds; normalise to YYYY-MM-DD."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)) or str(value).isdigit():
        try:
            return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    return str(value)[:10]


def _fetch_page(params: dict, timeout: float) -> dict:
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "FieldProof/2.x (biodiversity reference lookup)",
        "Accept": "application/json",
    })
    if _SSL_CTX is not None:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=_SSL_CTX))
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def search(lat: float, lon: float, radius_km: float, scientific_name: str = "",
           event_date_from: str = "", event_date_to: str = "",
           limit: int = 50, timeout: float | None = None) -> dict:
    """Search NBN Atlas occurrences near a point.

    Returns {"records": [...], "count": n, "total_reported": n|None,
             "truncated": bool, "disclaimer": str, "retrieved_at": iso}.
    Raises on transport failure — callers convert to a 502-style error.
    """
    timeout = timeout if timeout is not None else config.NBN_TIMEOUT_SECONDS
    limit = min(int(limit or 50), config.NBN_MAX_RECORDS_PER_QUERY, MAX_PAGES * PAGE_SIZE)
    records, offset, total = [], 0, None
    while len(records) < limit and offset < MAX_PAGES * PAGE_SIZE:
        params = {
            "q": scientific_name.strip() or "*:*",
            "lat": lat, "lon": lon, "radius": radius_km,
            "pageSize": PAGE_SIZE, "start": offset,
        }
        if event_date_from:
            params["date_from"] = event_date_from[:10]
        if event_date_to:
            params["date_to"] = event_date_to[:10]
        payload = _fetch_page(params, timeout)
        if total is None:
            total = payload.get("totalRecords")
        items = payload.get("occurrences") or []
        if not items:
            break
        for item in items:
            rid = _first(item.get("uuid"), item.get("occurrenceID"), item.get("id"))
            records.append({
                "record_id": f"nbn:{rid}",
                "source_record_id": _first(item.get("occurrenceID"), rid),
                "source_id": "nbn_atlas_live",
                "source_provider": _first(item.get("dataProviderName"), "NBN Atlas"),
                "dataset_title": _first(item.get("dataResourceName"), item.get("datasetTitle")),
                "scientific_name": _first(item.get("scientificName"), item.get("species")),
                "common_name": _first(item.get("vernacularName"), item.get("common_name")),
                "event_date": _event_date(item.get("eventDate")),
                "latitude": _first(item.get("decimalLatitude"), item.get("latitude")),
                "longitude": _first(item.get("decimalLongitude"), item.get("longitude")),
                "coordinate_uncertainty_m": _first(item.get("coordinateUncertaintyInMeters")),
                "occurrence_status": _first(item.get("occurrenceStatus"), item.get("occurrence_status")),
                "basis_of_record": _first(item.get("basisOfRecord"), item.get("basis_of_record")),
                "verification_status": _first(item.get("identificationVerificationStatus")),
                "licence": _first(item.get("license"), item.get("licence")),
                "attribution": _first(item.get("dataResourceName"), item.get("datasetTitle")),
                "dataset_url": "",
                "record_url": _first(item.get("occurrenceDetails"), item.get("uri")),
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
