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
    "coordinate_uncertainty_m", "spatial_resolution_m", "grid_reference",
    "record_confidentiality", "access_permission_ref",
    "commercial_use_allowed", "dataset_commercial_use_allowed",
    "commercial_use_provenance", "spatial_reference", "geometry_semantics",
    "geometry_json", "licence", "licence_url", "attribution", "dataset_url",
    "record_url", "source_file", "source_row", "retrieved_at",
    "data_limitations", "is_preview_record",
)


def _record_columns(conn) -> list[str]:
    """RECORD_COLUMNS intersected with the columns the DB actually has.

    Databases created before the spatial-resolution/access columns existed
    must keep working — missing columns are simply absent from results.
    """
    if hasattr(conn, "table_columns"):
        existing = set(conn.table_columns("external_reference_records"))
    else:
        existing = {r[1] for r in conn.execute(
            "PRAGMA table_info(external_reference_records)")}
    return [c for c in RECORD_COLUMNS if c in existing]


# Trigram FTS5 index over the free-text filter columns, built on the hosted
# reference database (scripts/build_reference_search_index.py). Leading-
# wildcard LIKE scans over a remote libsql database take minutes, so text
# filters go through the index when it exists; databases without it keep
# the LIKE path. Trigram matching needs >=3 token characters — shorter or
# punctuation-only terms fall back to LIKE.
_FTS_TABLE = "extref_text_fts"
_FTS_COLUMNS = {
    "scientific_name": ("scientific_name", "common_name"),
    "taxon_group": ("taxon_group",),
    "source_provider": ("source_provider",),
}


def _fts_available(conn) -> bool:
    """Probe for the FTS table on each call — connections are per-query and
    the schema check is a cheap local lookup on both providers."""
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            f"AND name='{_FTS_TABLE}'").fetchone()
        return bool(row)
    except Exception:
        return False


def _text_filter_clause(kind: str, term: str, fts: bool):
    """WHERE fragment + params for a free-text filter (LIKE or FTS)."""
    cols = _FTS_COLUMNS[kind]
    safe = term.replace('"', "").strip()
    if fts and len(safe) >= 3 and any(ch.isalnum() for ch in safe):
        match = " OR ".join(f'{c}:"{safe}"' for c in cols)
        return ("rowid IN (SELECT rowid FROM extref_text_fts "
                "WHERE extref_text_fts MATCH ?)", [match])
    if kind == "scientific_name":
        return ("(scientific_name LIKE ? OR common_name LIKE ?)",
                [f"%{term}%", f"%{term}%"])
    return (f"{cols[0]} LIKE ?", [f"%{term}%"])


def _row_to_record(row, distance_km=None) -> dict:
    rec = {c: row[c] for c in RECORD_COLUMNS if c in row.keys()}
    rec["not_project_survey_evidence"] = True
    rec["is_preview_record"] = bool(rec.get("is_preview_record"))
    rec["licence_class"] = licensing.classify(rec.get("licence"))
    if distance_km is not None:
        rec["distance_km"] = round(distance_km, 3)
    return rec


def status() -> dict:
    """Reference provider/database availability and counts."""
    provider = db.provider()
    remote = provider == "turso"
    out = {
        "available": False,
        "provider": provider,
        "remote": remote,
        "db_path": db.remote_label() if remote else str(db.effective_db_path()),
        "data_dir": str(db.data_dir()),
        "datasets": 0, "records": 0, "preview_records": 0,
        "packaged_fallback": False,
        "seeded": False,
        "message": "",
    }
    if remote:
        out["packaged_fallback"] = False
        if not db.remote_configured():
            out["message"] = ("Turso reference database is not configured: "
                              "set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN.")
            return out
    else:
        path = db.effective_db_path()
        out["db_path"] = str(path)
        out["packaged_fallback"] = path == db.packaged_db_path()
        out["available"] = path.is_file()
        if not out["available"]:
            out["message"] = ("Reference database not found. Run the import "
                              "(POST /biodiversity/import) after downloading "
                              "sources, or restore "
                              "fieldproof_reference_data.sqlite.")
            return out
    try:
        with db.connect() as conn:
            out["datasets"] = conn.execute(
                "SELECT COUNT(*) FROM external_reference_datasets").fetchone()[0]
            records = preview = None
            try:
                crow = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(record_count), 0), "
                    "COALESCE(SUM(preview_records), 0) "
                    "FROM external_reference_dataset_counts").fetchone()
                if crow and crow[0] == out["datasets"]:
                    records, preview = crow[1], crow[2]
            except Exception:
                pass
            if records is None:
                out["records"] = conn.execute(
                    "SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
                out["preview_records"] = conn.execute(
                    "SELECT COUNT(*) FROM external_reference_records "
                    "WHERE is_preview_record=1").fetchone()[0]
            else:
                out["records"], out["preview_records"] = records, preview
        out["available"] = True
        out["message"] = "ok"
    except Exception as exc:  # corrupt/partial DB must read as unavailable
        out["available"] = False
        out["message"] = f"Reference database unreadable: {exc}"
    return out


def datasets() -> list[dict]:
    """Registered datasets with record counts and licence summary."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM external_reference_datasets ORDER BY source_id"
        ).fetchall()
        source_ids = {row["source_id"] for row in rows}
        counts = {}
        try:
            counts = {
                row["source_id"]: (row["record_count"],
                                   row["preview_records"])
                for row in conn.execute(
                    "SELECT source_id, record_count, preview_records "
                    "FROM external_reference_dataset_counts")
            }
        except Exception:
            counts = {}
        if not all(source_id in counts for source_id in source_ids):
            # Pre-aggregated counts are an optional remote optimization;
            # older/local databases fall back to the indexed group-by scan.
            counts = {
                row["source_id"]: (row["n"], row["prev"])
                for row in conn.execute(
                    "SELECT source_id, COUNT(*) AS n, "
                    " SUM(is_preview_record) AS prev "
                    "FROM external_reference_records GROUP BY source_id")
            }
    out = []
    for row in rows:
        n, prev = counts.get(row["source_id"], (0, 0))
        try:
            groups = json.loads(row["organism_groups_json"] or "[]")
            caveats = json.loads(row["caveats_json"] or "[]")
            manifest = json.loads(row["source_manifest_json"] or "{}")
        except ValueError:
            groups, caveats, manifest = [], [], {}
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
            "access_status": manifest.get("access_status")
                or (row["access_status"] if "access_status" in row.keys() else None),
            "access_permission_ref": manifest.get("access_permission_ref")
                or (row["access_permission_ref"] if "access_permission_ref" in row.keys() else None),
            "requires_permission": bool(manifest.get("requires_permission")),
            "commercial_use_allowed": licensing.allows_commercial_use(manifest) if manifest else None,
            "sensitive_location_policy": manifest.get("sensitive_location_policy"),
            "quality_status": _dataset_quality(manifest, row, n, prev or 0),
        })
    return out


def _dataset_quality(manifest: dict, row, record_count: int,
                     preview_count: int) -> str:
    """Visible completeness/permission status for a reference dataset.

    The reference pack is NOT a comprehensive UK species-record database:
    several sources are sampled, provider-gated or preview-only, and
    per-record licences still need review. This status must be shown to
    users and carried into exports.
    """
    if record_count == 0:
        return "not_available"
    if preview_count and preview_count >= record_count:
        return "preview_dataset"
    access = (manifest.get("access") or "").strip()
    if access == "api_search_per_record_license_review" or \
            manifest.get("permission_status") == "pending" or \
            (manifest.get("requires_permission")
             and not manifest.get("commercial_use_allowed")):
        return "per_record_license_review"
    if access in ("data_request_required", "manual_authorized_import",
                  "authenticated_download") or \
            manifest.get("requires_permission"):
        return "provider_gated"
    if manifest.get("sampled"):
        return "sampled_dataset"
    return "complete_dataset"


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

    # Free-text filters are resolved inside the connection block: they use
    # the trigram FTS index when the database provides one.
    text_filters = []
    sci = (q.get("scientific_name") or "").strip()
    if sci:
        if q.get("scientific_name_exact"):
            where.append("scientific_name = ?")
            params.append(sci)
        else:
            text_filters.append(("scientific_name", sci))
    group = (q.get("taxon_group") or "").strip()
    if group:
        text_filters.append(("taxon_group", group))
    if q.get("source_id"):
        where.append("source_id = ?")
        params.append(q["source_id"])
    status = (q.get("occurrence_status") or "").strip()
    if status:
        where.append("occurrence_status = ?")
        params.append(status)
    kind = (q.get("record_kind") or "").strip()
    if kind:
        where.append("record_kind = ?")
        params.append(kind)
    provider = (q.get("source_provider") or "").strip()
    if provider:
        text_filters.append(("source_provider", provider))
    verification = (q.get("verification_status") or "").strip()
    if verification:
        where.append("verification_status = ?")
        params.append(verification)
    if q.get("spatial_resolution_m") not in (None, ""):
        where.append("spatial_resolution_m = ?")
        params.append(float(q["spatial_resolution_m"]))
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

    with db.connect() as conn:
        fts = _fts_available(conn) if text_filters else False
        for kind, term in text_filters:
            clause, clause_params = _text_filter_clause(kind, term, fts)
            where.append(clause)
            params += clause_params
        sql_where = (" WHERE " + " AND ".join(where)) if where else ""
        select_cols = ", ".join(_record_columns(conn))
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
        cols = ", ".join(_record_columns(conn))
        row = conn.execute(
            f"SELECT {cols} FROM external_reference_records "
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


def export_rows(q: dict, commercial_use: bool = False) -> tuple[list[str], list[list]]:
    """CSV-ready rows for export; includes licence/attribution columns.

    When ``commercial_use`` is set, EVERY record must individually pass
    the commercial-reuse check — a registered source, a recognised
    non-restricted record licence, and any required provider permission.
    Unknown source IDs, missing/unknown record licences and
    non-commercial records are all rejected; no dataset-wide flag can
    override a record's restrictive licence.
    """
    result = query({**q, "limit": MAX_LIMIT})
    if commercial_use:
        by_id = {s.get("id"): s for s in db.manifest().get("sources", [])}
        all_decisions = licensing.permission_decisions()
        decisions_cache: dict = {}
        blocked = []
        for r in result["records"]:
            source = by_id.get(r.get("source_id"))
            source_id = r.get("source_id")
            if source_id not in decisions_cache:
                decisions_cache[source_id] = [
                    d for d in all_decisions
                    if d.get("source_id") == source_id] if source_id else []
            if not licensing.allows_record_commercial_use(
                    r, source, decisions_cache.get(source_id)):
                blocked.append(r.get("record_id"))
        if blocked:
            shown = ", ".join(str(b) for b in blocked[:10])
            more = f" (+{len(blocked) - 10} more)" if len(blocked) > 10 else ""
            raise PermissionError(
                "Commercial export blocked: "
                f"{len(blocked)} record(s) lack confirmed commercial reuse "
                f"permission: {shown}{more}")
    cols = ["record_id", "source_id", "scientific_name", "common_name",
            "taxon_group", "record_kind", "quantity", "quantity_type",
            "event_date", "latitude", "longitude",
            "coordinate_uncertainty_m", "spatial_resolution_m", "grid_reference",
            "occurrence_status", "basis_of_record", "verification_status",
            "licence", "licence_class", "attribution",
            "dataset_url", "record_url", "is_preview_record",
            "dataset_quality_status",
            "not_project_survey_evidence"]
    # Dataset completeness/permission status travels with every export so
    # sampled, preview and provider-gated sources are visibly identified.
    try:
        quality_by_source = {d["source_id"]: d.get("quality_status")
                             for d in datasets()}
    except Exception:
        quality_by_source = {}
    rows = []
    for r in result["records"]:
        row = []
        for c in cols:
            if c == "dataset_quality_status":
                row.append(quality_by_source.get(r.get("source_id"), ""))
            else:
                row.append("" if r.get(c) is None else r.get(c))
        rows.append(row)
    return cols, rows
