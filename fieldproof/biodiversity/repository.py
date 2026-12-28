"""Read queries over the external reference SQLite database.

All functions return plain dicts; callers decide how much licence/attribution
detail to expose. Records are ALWAYS external context — never project
survey evidence.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from . import db, licensing, spatial

MAX_LIMIT = 500

# Columns safe to return to API consumers (raw_properties_json is excluded —
# it can be large and is source-specific; fetch it explicitly when needed).
RECORD_COLUMNS = (
    "record_id", "source_id", "source_record_id", "source_provider",
    "dataset_title", "record_kind", "taxon_group", "scientific_name",
    "common_name", "taxon_rank", "event_date", "event_date_start",
    "event_date_end", "occurrence_status", "basis_of_record",
    "verification_status", "quantity", "quantity_type", "activity_index",
    "sampling_effort", "latitude", "longitude", "easting", "northing",
    "coordinate_uncertainty_m", "spatial_reference", "geometry_semantics",
    "geometry_json", "licence", "licence_url", "attribution", "dataset_url",
    "record_url", "source_file", "source_row", "retrieved_at",
    "data_limitations", "is_preview_record",
)


def _row_to_record(row, distance_km=None) -> dict:
    rec = {c: row[c] for c in RECORD_COLUMNS if c in row.keys()}
    rec["not_project_survey_evidence"] = True
    rec["is_preview_record"] = bool(rec.get("is_preview_record"))
    rec["licence_class"] = licensing.classify(rec.get("licence"))
    if distance_km is not None:
        rec["distance_km"] = round(distance_km, 3)
    return rec


def status() -> dict:
    """Pack/database availability and counts for the status endpoint."""
    path = db.effective_db_path()
    out = {
        "available": path.is_file(),
        "db_path": str(path),
        "data_dir": str(db.data_dir()),
        "datasets": 0, "records": 0, "preview_records": 0,
        "packaged_fallback": path == db.packaged_db_path(),
        "seeded": False,
        "message": "",
    }
    if not out["available"]:
        out["message"] = ("Reference database not found. Run the import "
                          "(POST /biodiversity/import) after downloading "
                          "sources, or restore fieldproof_reference_data.sqlite.")
        return out
    try:
        with db.connect() as conn:
            out["datasets"] = conn.execute(
                "SELECT COUNT(*) FROM external_reference_datasets").fetchone()[0]
            out["records"] = conn.execute(
                "SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
            out["preview_records"] = conn.execute(
                "SELECT COUNT(*) FROM external_reference_records "
                "WHERE is_preview_record=1").fetchone()[0]
        out["message"] = "ok"
    except Exception as exc:  # corrupt/partial DB must read as unavailable
        out["available"] = False
        out["message"] = f"Reference database unreadable: {exc}"
    return out


def datasets() -> list[dict]:
    """Registered datasets with record counts and licence summary."""
    with db.connect() as conn:
        # One pass over the source_id index instead of two correlated
        # subqueries per dataset (much faster on large reference DBs).
        counts = {
            row["source_id"]: (row["n"], row["prev"])
            for row in conn.execute(
                "SELECT source_id, COUNT(*) AS n, "
                " SUM(is_preview_record) AS prev "
                "FROM external_reference_records GROUP BY source_id")
        }
        rows = conn.execute(
            "SELECT * FROM external_reference_datasets ORDER BY source_id"
        ).fetchall()
    out = []
    for row in rows:
        n, prev = counts.get(row["source_id"], (0, 0))
        try:
            groups = json.loads(row["organism_groups_json"] or "[]")
            caveats = json.loads(row["caveats_json"] or "[]")
        except ValueError:
            groups, caveats = [], []
        out.append({
            "source_id": row["source_id"], "title": row["title"],
            "provider": row["provider"], "organism_groups": groups,
            "data_kind": row["data_kind"], "period": row["period"],
            "format": row["format"], "access_mode": row["access_mode"],
            "licence": row["licence"], "licence_url": row["licence_url"],
            "attribution": row["attribution"], "landing_url": row["landing_url"],
            "download_url": row["download_url"], "caveats": caveats,
            "record_count": n,
            "preview_records": prev or 0,
            "licence_class": licensing.classify(row["licence"]),
        })
    return out


def _date_bounds(record: dict, date_from: str, date_to: str) -> bool:
    """Inclusive overlap check against event_date or start/end range."""
    def _d(s):
        s = (s or "")[:10]
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return None
    lo, hi = _d(date_from), _d(date_to)
    if lo is None and hi is None:
        return True
    start = _d(record.get("event_date_start")) or _d(record.get("event_date"))
    end = _d(record.get("event_date_end")) or start
    if start is None:
        return True  # undated records stay visible; date filters are opt-in
    if lo and end and end < lo:
        return False
    if hi and start and start > hi:
        return False
    return True


def query(q: dict) -> dict:
    """Filtered record search. `q` is a RecordQuery-shaped dict.

    Spatial queries use a SQL bounding-box prefilter plus exact haversine
    confirmation in Python. Results are capped; `total` is the pre-cap count
    when it can be computed cheaply (non-spatial queries only).
    """
    limit = min(int(q.get("limit") or 50), MAX_LIMIT)
    offset = max(0, int(q.get("offset") or 0))
    where, params = [], []

    sci = (q.get("scientific_name") or "").strip()
    if sci:
        where.append("(scientific_name LIKE ? OR common_name LIKE ?)")
        params += [f"%{sci}%", f"%{sci}%"]
    group = (q.get("taxon_group") or "").strip()
    if group:
        where.append("taxon_group LIKE ?")
        params.append(f"%{group}%")
    if q.get("source_id"):
        where.append("source_id = ?")
        params.append(q["source_id"])
    status = (q.get("occurrence_status") or "").strip()
    if status:
        where.append("occurrence_status = ?")
        params.append(status)
    if not q.get("include_preview", True):
        where.append("is_preview_record = 0")

    has_spatial = q.get("lat") is not None and q.get("lon") is not None
    centre = None
    if has_spatial:
        lat, lon = float(q["lat"]), float(q["lon"])
        radius = float(q.get("radius_km") or 5.0)
        centre = (lat, lon, radius)
        min_lat, max_lat, min_lon, max_lon = spatial.bounding_box(lat, lon, radius)
        where.append("latitude IS NOT NULL AND longitude IS NOT NULL")
        where.append("latitude BETWEEN ? AND ?")
        params += [min_lat, max_lat]
        where.append("longitude BETWEEN ? AND ?")
        params += [min_lon, max_lon]

    date_from, date_to = (q.get("date_from") or "")[:10], (q.get("date_to") or "")[:10]

    sql_where = (" WHERE " + " AND ".join(where)) if where else ""
    select_cols = ", ".join(RECORD_COLUMNS)
    with db.connect() as conn:
        total = None
        if not has_spatial:
            total = conn.execute(
                f"SELECT COUNT(*) FROM external_reference_records{sql_where}",
                params).fetchone()[0]
        # Over-fetch for spatial post-filtering and date filtering.
        fetch_cap = MAX_LIMIT * 4 if (has_spatial or date_from or date_to) else limit + offset
        rows = conn.execute(
            f"SELECT {select_cols} FROM external_reference_records{sql_where} "
            f"ORDER BY scientific_name, event_date LIMIT ?",
            params + [fetch_cap]).fetchall()

    records = []
    for row in rows:
        rec = _row_to_record(row)
        if not _date_bounds(rec, date_from, date_to):
            continue
        if has_spatial:
            lat, lon, radius = centre
            d = spatial.haversine_km(lat, lon, rec["latitude"], rec["longitude"])
            if d > radius:
                continue
            rec["distance_km"] = round(d, 3)
        records.append(rec)
    if has_spatial:
        records.sort(key=lambda r: (r["distance_km"], r["scientific_name"] or ""))
    else:
        records.sort(key=lambda r: (r["scientific_name"] or "", r["event_date"] or ""))
    page = records[offset:offset + limit]
    return {"records": page, "count": len(page),
            "total": total if total is not None else len(records),
            "limit": limit, "offset": offset,
            "filters": {k: v for k, v in q.items() if v not in ("", None, False)}}


def get(record_id: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute(
            f"SELECT {', '.join(RECORD_COLUMNS)} FROM external_reference_records "
            "WHERE record_id = ?", (record_id,)).fetchone()
    return _row_to_record(row) if row else None


def raw_properties(record_id: str) -> dict | None:
    """Full raw_properties_json for detail views; may be large."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT raw_properties_json FROM external_reference_records "
            "WHERE record_id = ?", (record_id,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["raw_properties_json"] or "{}")
    except ValueError:
        return {"unparsed": row["raw_properties_json"]}


# ---------------------------------------------------------------- links ----
# Links live in the app document store (not the reference DB) so they
# survive reference-data re-imports, which replace the whole SQLite file.

_LINKS_RUN = "biodiversity"
_LINKS_KIND = "link"


def create_link(link: dict, created_by: str = "") -> dict:
    import uuid
    from .. import store
    link_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    body = {"link_id": link_id, "record_id": link["record_id"],
            "project": link.get("project") or None,
            "run_id": link.get("run_id") or None,
            "note": link.get("note") or None,
            "query_context": link.get("query_context") or {},
            "created_by": created_by or None, "created_at": created_at}
    store.put(_LINKS_RUN, _LINKS_KIND, link_id, body)
    return body


def links(project: str = "", run_id: str = "", record_id: str = "") -> list[dict]:
    from .. import store
    out = []
    for body in store.all_(_LINKS_RUN, _LINKS_KIND).values():
        if project and body.get("project") != project:
            continue
        if run_id and body.get("run_id") != run_id:
            continue
        if record_id and body.get("record_id") != record_id:
            continue
        out.append(body)
    out.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return out[:500]


def export_rows(q: dict) -> tuple[list[str], list[list]]:
    """CSV-ready rows for export; includes licence/attribution columns."""
    result = query({**q, "limit": MAX_LIMIT})
    cols = ["record_id", "source_id", "scientific_name", "common_name",
            "taxon_group", "event_date", "latitude", "longitude",
            "coordinate_uncertainty_m", "occurrence_status", "basis_of_record",
            "quantity", "licence", "licence_class", "attribution",
            "dataset_url", "record_url", "is_preview_record",
            "not_project_survey_evidence"]
    rows = [[("" if r.get(c) is None else r.get(c)) for c in cols]
            for r in result["records"]]
    return cols, rows
