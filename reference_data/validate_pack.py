#!/usr/bin/env python3
"""Validate the FieldProof biodiversity reference-data pack and refresh reports."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, sqlite3
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
OPEN_ACCESS = {"open_download", "open_download_with_attribution"}

# Sidecar files written by the dedicated downloader scripts. Their presence is
# documented provider-API provenance, distinct from a plain HTTP download.
KNOWN_SIDECARS = {
    "gbif_download_metadata.json": "gbif_occurrence_download_api",
    "gbif_dataset_metadata.json": "gbif_occurrence_search_api",
    "zenodo_record_metadata.json": "zenodo_record_download_api",
    "webs_annual_summary_provenance.json": "webs_report_online_extract",
}
_SIDECAR_TIME_KEYS = ("downloaded_at", "retrieved_at", "generated_at", "created_at")
# Preferred ordering for choosing a source's primary original file.
_PRIMARY_EXT_RANK = {".csv": 0, ".zip": 1, ".xlsx": 2, ".xls": 3, ".geojson": 4,
                    ".json": 5, ".txt": 6, ".tab": 7, ".pdf": 8}


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _preview_row_count(data_dir: Path) -> int:
    path = data_dir / "normalized" / "reference_records_preview.csv"
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return max(0, sum(1 for _ in csv.DictReader(f)))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _permission_status(src: dict) -> str:
    """Permission comes only from the manifest's explicit permission_status.

    A successful import proves rows were loaded, never that the provider
    authorised their use.
    """
    if src.get("permission_status") == "approved":
        return "approved"
    if not src.get("requires_permission"):
        return "not_required"
    return "pending"


def _access_method(src: dict, sidecar_names: set) -> str:
    via = src.get("download_via") or ""
    if "gbif" in via:
        return "gbif_occurrence_download_api"
    if "zenodo" in via:
        return "zenodo_record_download_api"
    for name in sorted(sidecar_names):
        if name in KNOWN_SIDECARS:
            return KNOWN_SIDECARS[name]
    if src.get("access") in OPEN_ACCESS:
        return "open_http_download"
    if src.get("access") == "authenticated_download":
        return "registered_account_csv_export"
    if "api" in (src.get("access") or ""):
        return "api_search_export"
    return "manual_or_controlled_import"


def _sidecar_acquired_at(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        for key in _SIDECAR_TIME_KEYS:
            if data.get(key):
                return data[key]
    return None


def build_source_artifacts(data_dir: Path, sources: list[dict]) -> dict:
    """Hash every raw publisher file and record per-source acquisition provenance.

    Writes reports/source_artifacts.json. Every source that contributes
    imported rows must appear here with at least one hashed original file (or
    documented provider-API provenance), so a database can be reproduced and
    audited file-by-file.
    """
    artifacts = {}
    for src in sources:
        sid = src["id"]
        raw_dir = data_dir / "raw" / sid
        paths = ([p for p in sorted(raw_dir.rglob("*")) if p.is_file()]
                 if raw_dir.is_dir() else [])
        if not paths:
            continue
        files = [{"path": str(p.relative_to(data_dir)), "bytes": p.stat().st_size,
                  "sha256": _sha256_file(p)} for p in paths]
        sidecar_names = {p.name for p in paths} & set(KNOWN_SIDECARS)
        acquired_at = None
        for p in paths:
            if p.name in KNOWN_SIDECARS:
                acquired_at = acquired_at or _sidecar_acquired_at(p)
        if acquired_at is None:
            acquired_at = datetime.fromtimestamp(
                max(p.stat().st_mtime for p in paths), timezone.utc).isoformat()
        def _primary_key(f):
            path = Path(f["path"])
            if path.name in KNOWN_SIDECARS:
                return (9, f["path"])
            return (_PRIMARY_EXT_RANK.get(path.suffix.lower(), 5), f["path"])
        primary = min(files, key=_primary_key)["path"]
        artifacts[sid] = {
            "source_id": sid,
            "title": src.get("title"),
            "provider": src.get("provider"),
            "license": src.get("license"),
            "original_filename": primary,
            "files": files,
            "file_count": len(files),
            "acquired_at": acquired_at,
            "access_method": _access_method(src, sidecar_names),
            "permission_status": _permission_status(src),
            "commercial_use_allowed": src.get("commercial_use_allowed"),
            "provenance_note": src.get("provenance_note"),
        }
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "data_dir": str(data_dir), "artifacts": artifacts}
    _write_json(data_dir / "reports" / "source_artifacts.json", payload)
    return artifacts


def _acquisition_status(data_dir: Path, sources: list[dict], csv_rows: int,
                        db_records: int, preview_records: int,
                        artifact_ids: set) -> dict:
    download_report = _read_json(data_dir / "reports" / "download_report.json", {})
    normalization_report = _read_json(data_dir / "reports" / "normalization_report.json", {})
    results = download_report.get("results", [])
    by_source = {r.get("source_id"): r for r in results if isinstance(r, dict)}
    open_sources = [s for s in sources if s.get("access") in OPEN_ACCESS]
    open_ids = {s["id"] for s in open_sources}
    reported_ids = {sid for sid, r in by_source.items()
                    if r.get("status") in ("downloaded", "already_present")}
    # Acquisition evidence comes from the download report AND from raw files on
    # disk (GBIF/Zenodo/WeBS sidecars, manual authorised exports). The general
    # download_report.json only covers download_sources.py runs.
    acquired_ids = reported_ids | artifact_ids
    failed = [r for r in results if r.get("status") == "failed"]
    missing_open = sorted(open_ids - acquired_ids)
    rows_by_source = normalization_report.get("rows_by_source", {})
    capped = sorted(sid for sid, entry in rows_by_source.items()
                    if isinstance(entry, dict) and entry.get("rows_capped"))

    def _rows(sid):
        return rows_by_source.get(sid, {}).get("rows", 0)

    pending_permission = sorted(
        s["id"] for s in sources if _rows(s["id"]) and _permission_status(s) == "pending")
    commercial_restricted = sorted(
        s["id"] for s in sources
        if _rows(s["id"]) and (s.get("requires_permission")
                               or s.get("commercial_use_allowed") is False))
    manual = sorted(s["id"] for s in sources
                    if s.get("access") not in OPEN_ACCESS
                    and not rows_by_source.get(s["id"], {}).get("rows"))
    all_open_downloaded = not missing_open and not failed
    all_open_rows_complete = all(
        not rows_by_source.get(sid, {}).get("rows_capped") for sid in open_ids)
    complete_bulk = bool(open_ids) and all_open_downloaded and all_open_rows_complete
    if db_records == 0:
        status = "starter_pack_no_imported_records"
    elif complete_bulk:
        status = "open_bulk_reference_data_imported"
    else:
        status = "partial_bulk_reference_data_imported"
    return {
        "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registered_source_count": len(sources),
        "direct_open_download_source_count": len(open_sources),
        "restricted_or_request_or_api_source_count": len(sources) - len(open_sources),
        "download_report_created_at": download_report.get("created_at"),
        "downloaded_source_count": len(acquired_ids),
        "download_report_source_count": len(reported_ids),
        "provenance_artifact_source_count": len(artifact_ids),
        "failed_downloads": failed,
        "missing_open_downloads": missing_open,
        "pending_permission_source_ids": pending_permission,
        "commercial_restriction_source_ids": commercial_restricted,
        "source_artifacts_report": "reports/source_artifacts.json",
        "normalization_report_created_at": normalization_report.get("created_at"),
        "normalized_csv_rows": csv_rows,
        "normalization_report_rows": normalization_report.get("rows"),
        "database_records": db_records,
        "preview_records_in_database": preview_records,
        "bundled_real_source_rows": _preview_row_count(data_dir),
        "sampled_source_ids": capped,
        "manual_or_controlled_source_ids": manual,
        "complete_publisher_bulk_files_downloaded": complete_bulk,
        "external_records_are_project_survey_evidence": False,
        "reason": (
            "Open publisher downloads were imported with documented sampling/manual-access gaps. "
            if status == "partial_bulk_reference_data_imported" else
            "No imported reference records are present yet. " if db_records == 0 else
            "All registered open-download sources were downloaded and imported without row caps. "
        ) + "Controlled-access and per-record-licence sources still require provider approval; "
          "imported rows never imply permission.",
        "how_to_complete": (
            "Run reference_data/bootstrap_reference_data.py with the project latitude/longitude "
            "for the optional bounded NBN Atlas adapter, or run download_sources.py --all-open, "
            "download_nbn_occurrences.py, normalize_sources.py and import_into_sqlite.py --replace. "
            "For account/request-gated sources see reference_data/manual_imports/README.md and "
            "download_gbif_dataset.py / download_zenodo_record.py."
        ),
        "notes": [
            "Several EA archives, the GBIF butterfly occurrence archive and WeBS extracts are sampled with --max-rows-per-source; see normalization_report.json rows_by_source.",
            "BTO Bird Atlas is CC BY-NC 4.0: imported for non-commercial reference only; commercial reuse requires BTO permission.",
            "ARG UK Record Pool records are CC BY-NC record-level; commercial reuse requires provider/recorder permission.",
            "PTES dormouse and water vole sources await authorised provider exports (ndmp@ptes.org / watervoles@ptes.org).",
            "External reference rows are not project-collected survey evidence."
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root (default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    p.add_argument("--db", type=Path, default=None,
                   help="Reference SQLite path (default: FIELDPROOF_REFERENCE_DB or <data-dir>/fieldproof_reference_data.sqlite)")
    args = p.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    manifest_path = data_dir / "sources.json"
    if not manifest_path.is_file():
        manifest_path = HERE / "sources.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources = manifest["sources"]
    ids = [s["id"] for s in sources]
    assert len(ids) == len(set(ids)), "Duplicate source IDs"
    assert len(sources) >= 1, "No sources registered"

    artifacts = build_source_artifacts(data_dir, sources)
    artifact_ids = set(artifacts)

    records_path = data_dir / "normalized" / "reference_records.csv"
    assert records_path.exists(), "Normalized CSV missing"
    csv.field_size_limit(100_000_000)
    known = set(ids)
    records_seen = 0
    duplicate_ids = 0
    seen_ids = set()
    csv_counts = {}
    with records_path.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            records_seen += 1
            rid = r.get("record_id", "")
            if rid in seen_ids:
                duplicate_ids += 1
            seen_ids.add(rid)
            sid = r["source_id"]
            assert sid in known, f"Unknown source ID: {sid}"
            csv_counts[sid] = csv_counts.get(sid, 0) + 1
            assert r["not_project_survey_evidence"].lower() in ("true", "1", "yes"), f"Project evidence flag missing: {rid}"
            for col, lo, hi in (("latitude", -90, 90), ("longitude", -180, 180)):
                if r.get(col):
                    v = float(r[col])
                    assert lo <= v <= hi, f"Invalid {col} on {rid}"
    assert duplicate_ids == 0, f"Duplicate normalized record_id values: {duplicate_ids}"

    db = args.db or Path(os.getenv(
        "FIELDPROOF_REFERENCE_DB", str(data_dir / "fieldproof_reference_data.sqlite")))
    assert db.exists(), "SQLite file missing; run import_into_sqlite.py"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        source_count = conn.execute("SELECT COUNT(*) FROM external_reference_datasets").fetchone()[0]
        record_count = conn.execute("SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
        unsafe_count = conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE not_project_survey_evidence<>1").fetchone()[0]
        preview_count = conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE is_preview_record=1").fetchone()[0]
        db_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT source_id, COUNT(*) FROM external_reference_records GROUP BY source_id")}
    finally:
        conn.close()
    assert source_count == len(sources), f"Database has {source_count} source rows; expected {len(sources)}"
    assert record_count == records_seen, f"Database has {record_count} records; normalized CSV has {records_seen}"
    assert unsafe_count == 0, "Found external reference data incorrectly tagged as project evidence"

    # Per-source reconciliation: normalized CSV, normalization report and
    # SQLite must agree for every source, and every imported source must have
    # hashed raw-file provenance (or documented provider-API sidecars).
    norm_report = _read_json(data_dir / "reports" / "normalization_report.json", {})
    report_counts = {sid: (entry.get("rows", 0) if isinstance(entry, dict) else 0)
                     for sid, entry in norm_report.get("rows_by_source", {}).items()}
    reconciliation = {}
    count_mismatches = []
    for s in sources:
        sid = s["id"]
        reconciliation[sid] = {
            "normalized_csv": csv_counts.get(sid, 0),
            "sqlite": db_counts.get(sid, 0),
            "normalization_report": report_counts.get(sid, 0),
        }
        if not (csv_counts.get(sid, 0) == db_counts.get(sid, 0)
                == report_counts.get(sid, 0)):
            count_mismatches.append(sid)
    assert not count_mismatches, f"Per-source count mismatch: {count_mismatches}"
    missing_artifacts = sorted(sid for sid, n in csv_counts.items()
                               if n and sid not in artifact_ids)
    assert not missing_artifacts, (
        f"Imported sources without raw-file provenance artifacts: {missing_artifacts}")

    dedupe_report = None
    if csv_counts.get("arg_uk_record_pool"):
        dedupe_path = data_dir / "reports" / "arg_uk_record_pool_dedupe_report.json"
        duplicate_rows_path = data_dir / "reports" / "arg_uk_record_pool_duplicate_rows.csv"
        assert dedupe_path.is_file(), "ARG UK dedupe report missing"
        assert duplicate_rows_path.is_file(), "ARG UK duplicate-row audit missing"
        dedupe_report = _read_json(dedupe_path, {})
        assert dedupe_report.get("unique_exact_rows") == csv_counts["arg_uk_record_pool"], (
            "ARG UK dedupe report does not match normalized row count")
        assert (dedupe_report.get("original_rows")
                == (dedupe_report.get("exact_duplicate_rows_removed") or 0)
                + (dedupe_report.get("unique_exact_rows") or 0)), (
            "ARG UK dedupe report row arithmetic does not reconcile")
        arg_hashes = {f.get("sha256") for f in
                      artifacts.get("arg_uk_record_pool", {}).get("files", [])}
        assert dedupe_report.get("original_sha256") in arg_hashes, (
            "ARG UK original export SHA-256 missing from source artifacts")
        assert dedupe_report.get("deduplicated_sha256") in arg_hashes, (
            "ARG UK deduplicated CSV SHA-256 missing from source artifacts")

    result = {
        "status": "passed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registered_sources": source_count,
        "normalized_csv_rows": records_seen,
        "normalized_records": record_count,
        "database_records": record_count,
        "preview_records": preview_count,
        "project_survey_evidence_misclassified": unsafe_count,
        "per_source_reconciliation": reconciliation,
        "source_data_quality": ({
            "arg_uk_record_pool": {
                "dedupe_report": "reports/arg_uk_record_pool_dedupe_report.json",
                "duplicate_rows_report": "reports/arg_uk_record_pool_duplicate_rows.csv",
                "original_rows": dedupe_report.get("original_rows"),
                "exact_duplicate_rows_removed": dedupe_report.get("exact_duplicate_rows_removed"),
                "unique_exact_rows": dedupe_report.get("unique_exact_rows"),
                "repeated_record_id_groups": dedupe_report.get("repeated_record_id_groups"),
                "record_id_groups_with_different_row_content": dedupe_report.get("record_id_groups_with_different_row_content"),
                "original_sha256": dedupe_report.get("original_sha256"),
                "deduplicated_sha256": dedupe_report.get("deduplicated_sha256"),
            }
        } if dedupe_report else {}),
        "source_artifacts": "reports/source_artifacts.json",
        "note": "Validation compares per-source counts across the normalization report, normalized CSV and SQLite, checks source IDs, coordinates, evidence flags and raw-file provenance (SHA-256).",
    }
    reports_dir = data_dir / "reports"
    _write_json(reports_dir / "validation_report.json", result)
    _write_json(reports_dir / "data_acquisition_status.json",
                _acquisition_status(data_dir, sources, records_seen, record_count,
                                    preview_count, artifact_ids))
    # Per-source access ledger: distinguishes 'download unavailable' from
    # 'awaiting provider permission' so dashboards report states honestly.
    rows_by_source = norm_report.get("rows_by_source", {})
    ledger = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": [{
            "source_id": s["id"],
            "access": s.get("access"),
            "access_status": s.get("access_status"),
            "download_status": ("imported" if rows_by_source.get(s["id"], {}).get("rows")
                                else ("open_download_pending" if s.get("access") in OPEN_ACCESS
                                      and not s.get("download_via")
                                      else ("scripted_download_pending" if s.get("download_via")
                                            else ("credentials_required" if s.get("access") == "authenticated_download"
                                                  else "awaiting_permission_or_manual_import")))),
            "permission_status": _permission_status(s),
            "commercial_use_allowed": s.get("commercial_use_allowed"),
            "sensitive_location_policy": s.get("sensitive_location_policy"),
            "normalized_rows": rows_by_source.get(s["id"], {}).get("rows", 0),
        } for s in sources],
    }
    _write_json(reports_dir / "access_ledger.json", ledger)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
