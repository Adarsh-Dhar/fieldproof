#!/usr/bin/env python3
"""Import normalized biodiversity reference records into a separate SQLite DB.

This creates reference_data/fieldproof_reference_data.sqlite by default. It never
writes to FieldProof's project observations or audit tables.
"""
from __future__ import annotations
import argparse, csv, json, os, sqlite3
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent

def resolve_data_dir(cli_value=None):
    """Mutable data root: --data-dir > FIELDPROOF_REFERENCE_DATA_DIR > pack dir."""
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()

DATA_DIR = resolve_data_dir()
DEFAULT_CSV = DATA_DIR / "normalized" / "reference_records.csv"
DEFAULT_DB = Path(os.getenv("FIELDPROOF_REFERENCE_DB",
                             str(DATA_DIR / "fieldproof_reference_data.sqlite")))
DEFAULT_JSONL = DATA_DIR / "normalized" / "reference_records.jsonl"

TEXT_FIELDS = [
    "record_id", "source_id", "source_record_id", "source_provider", "dataset_title", "record_kind",
    "taxon_group", "scientific_name", "common_name", "taxon_rank", "event_date", "event_date_start",
    "event_date_end", "occurrence_status", "basis_of_record", "verification_status", "quantity_type",
    "sampling_effort", "spatial_reference", "geometry_semantics", "grid_reference",
    "record_confidentiality", "access_permission_ref", "licence", "licence_url", "attribution",
    "dataset_url", "record_url", "source_file", "raw_properties_json", "retrieved_at", "data_limitations",
    "commercial_use_allowed", "dataset_commercial_use_allowed", "commercial_use_provenance"
]
NUMERIC_FIELDS = ["quantity", "activity_index", "latitude", "longitude", "easting", "northing",
                  "coordinate_uncertainty_m", "spatial_resolution_m"]
BOOL_FIELDS = ["not_project_survey_evidence", "is_preview_record"]

# Columns added after the original schema; applied via ALTER TABLE when an
# existing database predates them (CREATE TABLE IF NOT EXISTS alone cannot
# evolve an existing table).
MIGRATION_COLUMNS = {
    "external_reference_records": [
        ("spatial_resolution_m", "REAL"),
        ("grid_reference", "TEXT"),
        ("record_confidentiality", "TEXT"),
        ("access_permission_ref", "TEXT"),
        ("commercial_use_allowed", "TEXT"),
        ("dataset_commercial_use_allowed", "TEXT"),
        ("commercial_use_provenance", "TEXT"),
    ],
    "external_reference_datasets": [
        ("access_status", "TEXT"),
        ("commercial_use_allowed", "TEXT"),
        ("requires_permission", "TEXT"),
        ("sensitive_location_policy", "TEXT"),
        ("access_permission_ref", "TEXT"),
    ],
}

DDL = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS external_reference_datasets (
  source_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  provider TEXT NOT NULL,
  organism_groups_json TEXT NOT NULL,
  data_kind TEXT,
  period TEXT,
  format TEXT,
  access_mode TEXT,
  licence TEXT,
  licence_url TEXT,
  attribution TEXT,
  landing_url TEXT,
  download_url TEXT,
  caveats_json TEXT NOT NULL,
  source_manifest_json TEXT NOT NULL,
  access_status TEXT,
  commercial_use_allowed TEXT,
  requires_permission TEXT,
  sensitive_location_policy TEXT,
  access_permission_ref TEXT,
  registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS external_reference_dataset_counts (
  source_id TEXT PRIMARY KEY,
  record_count INTEGER NOT NULL,
  preview_records INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS external_reference_records (
  record_id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  source_record_id TEXT,
  source_provider TEXT,
  dataset_title TEXT,
  record_kind TEXT,
  taxon_group TEXT,
  scientific_name TEXT,
  common_name TEXT,
  taxon_rank TEXT,
  event_date TEXT,
  event_date_start TEXT,
  event_date_end TEXT,
  occurrence_status TEXT,
  basis_of_record TEXT,
  verification_status TEXT,
  quantity REAL,
  quantity_type TEXT,
  activity_index REAL,
  sampling_effort TEXT,
  latitude REAL,
  longitude REAL,
  easting REAL,
  northing REAL,
  coordinate_uncertainty_m REAL,
  spatial_resolution_m REAL,
  grid_reference TEXT,
  record_confidentiality TEXT,
  access_permission_ref TEXT,
  commercial_use_allowed TEXT,
  dataset_commercial_use_allowed TEXT,
  commercial_use_provenance TEXT,
  spatial_reference TEXT,
  geometry_semantics TEXT,
  geometry_json TEXT,
  licence TEXT,
  licence_url TEXT,
  attribution TEXT,
  dataset_url TEXT,
  record_url TEXT,
  source_file TEXT,
  source_row TEXT,
  raw_properties_json TEXT,
  retrieved_at TEXT,
  data_limitations TEXT,
  not_project_survey_evidence INTEGER NOT NULL DEFAULT 1 CHECK(not_project_survey_evidence=1),
  is_preview_record INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY(source_id) REFERENCES external_reference_datasets(source_id)
);
CREATE INDEX IF NOT EXISTS idx_extref_taxon ON external_reference_records(scientific_name, taxon_group);
CREATE INDEX IF NOT EXISTS idx_extref_location ON external_reference_records(latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_extref_event_date ON external_reference_records(event_date, event_date_start, event_date_end);
CREATE INDEX IF NOT EXISTS idx_extref_source ON external_reference_records(source_id);
CREATE INDEX IF NOT EXISTS idx_extref_preview ON external_reference_records(is_preview_record);
CREATE INDEX IF NOT EXISTS idx_extref_source_preview ON external_reference_records(source_id, is_preview_record);
CREATE INDEX IF NOT EXISTS idx_extref_name_event ON external_reference_records(scientific_name, event_date);
CREATE INDEX IF NOT EXISTS idx_extref_preview_name_event ON external_reference_records(is_preview_record, scientific_name, event_date);
"""

def as_float(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None

def as_bool(value, default=False):
    if value in (None, ""):
        return int(default)
    return int(str(value).strip().lower() in {"1", "true", "yes", "y"})

def migrate(conn):
    """Add columns introduced after the original schema to existing DBs."""
    for table, columns in MIGRATION_COLUMNS.items():
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _manifest_flag(src, key):
    value = src.get(key)
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def typed_record(row):
    result = dict(row)
    for key in NUMERIC_FIELDS:
        result[key] = as_float(row.get(key))
    for key in BOOL_FIELDS:
        if key in result:
            result[key] = bool(as_bool(result.get(key), key == "not_project_survey_evidence"))
    raw = row.get("raw_properties_json") or "{}"
    try:
        result["raw_properties"] = json.loads(raw)
    except json.JSONDecodeError:
        result["raw_properties"] = {"unparsed_source_value": raw}
    result.pop("raw_properties_json", None)
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, default=None, help="Normalized CSV created by normalize_sources.py")
    p.add_argument("--db", type=Path, default=None, help="Destination SQLite database")
    p.add_argument("--jsonl", type=Path, default=None, help="Destination typed JSON Lines file")
    p.add_argument("--replace", action="store_true", help="Replace the destination database before import")
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root for normalized/ inputs and the default DB "
                        "(default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    p.add_argument("--max-rows", type=int, default=int(os.getenv("FIELDPROOF_REFERENCE_MAX_ROWS", "500000")),
                   help="Safety cap on rows imported per run")
    p.add_argument("--max-row-bytes", type=int, default=int(os.getenv("FIELDPROOF_REFERENCE_MAX_ROW_BYTES", "1048576")),
                   help="Skip rows whose serialized payload exceeds this many bytes (default: 1 MiB)")
    args = p.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    csv_path = args.csv or (data_dir / "normalized" / "reference_records.csv")
    db_path = args.db or Path(os.getenv("FIELDPROOF_REFERENCE_DB",
                                        str(data_dir / "fieldproof_reference_data.sqlite")))
    jsonl_path = args.jsonl or (data_dir / "normalized" / "reference_records.jsonl")
    if not csv_path.exists():
        raise SystemExit(f"Normalized CSV not found: {csv_path}. Run normalize_sources.py first.")
    manifest = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    sources = manifest.get("sources", [])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    if args.replace and db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(DDL)
        migrate(conn)
        registered_at = datetime.now(timezone.utc).isoformat()
        for src in sources:
            conn.execute("""INSERT OR REPLACE INTO external_reference_datasets
              (source_id,title,provider,organism_groups_json,data_kind,period,format,access_mode,licence,licence_url,attribution,landing_url,download_url,caveats_json,source_manifest_json,access_status,commercial_use_allowed,requires_permission,sensitive_location_policy,access_permission_ref,registered_at)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (src["id"],src["title"],src["provider"],json.dumps(src.get("organism_groups",[])),src.get("data_kind"),src.get("period"),src.get("format"),src.get("access"),src.get("license"),src.get("license_url"),src.get("attribution"),src.get("landing_url"),src.get("download_url"),json.dumps(src.get("caveats",[])),json.dumps(src,ensure_ascii=False),src.get("access_status"),_manifest_flag(src,"commercial_use_allowed"),_manifest_flag(src,"requires_permission"),src.get("sensitive_location_policy"),src.get("access_permission_ref"),registered_at))
        records = 0
        rows_seen = 0
        rows_written = 0
        skipped_large = 0
        skipped_missing = 0
        duplicate_record_ids = 0
        seen_record_ids = set()
        csv_source_counts = {}
        insert_cols = TEXT_FIELDS + NUMERIC_FIELDS + ["geometry_json", "source_row"] + BOOL_FIELDS
        sql = "INSERT OR REPLACE INTO external_reference_records (" + ",".join(insert_cols) + ") VALUES (" + ",".join("?" for _ in insert_cols) + ")"
        batch = []
        BATCH_SIZE = int(os.getenv("FIELDPROOF_REFERENCE_BATCH_SIZE", "500"))

        def flush():
            if batch:
                conn.executemany(sql, batch)
                batch.clear()

        csv.field_size_limit(100_000_000)
        with csv_path.open("r",encoding="utf-8-sig",newline="") as f, jsonl_path.open("w",encoding="utf-8") as jf:
            reader = csv.DictReader(f)
            for row in reader:
                rows_seen += 1
                if rows_seen > args.max_rows:
                    raise SystemExit(f"Row limit reached ({args.max_rows}); refusing to import partial dataset. Raise --max-rows or split the input.")
                if not row.get("record_id") or not row.get("source_id"):
                    skipped_missing += 1
                    continue
                if row.get("not_project_survey_evidence", "true").lower() not in ("true", "1", "yes"):
                    raise ValueError(f"Refusing to import a project-evidence row as external reference data: {row.get('record_id')}")
                payload_bytes = len((row.get("raw_properties_json") or "")) + len(json.dumps(row, ensure_ascii=False, default=str))
                if payload_bytes > args.max_row_bytes:
                    skipped_large += 1
                    continue
                typed = typed_record(row)
                jf.write(json.dumps(typed,ensure_ascii=False,separators=(",",":")) + "\n")
                sid = row.get("source_id", "")
                csv_source_counts[sid] = csv_source_counts.get(sid, 0) + 1
                record_id = row.get("record_id", "")
                if record_id in seen_record_ids:
                    duplicate_record_ids += 1
                seen_record_ids.add(record_id)
                rows_written += 1
                batch.append([
                    *[row.get(k, "") for k in TEXT_FIELDS],
                    *[as_float(row.get(k)) for k in NUMERIC_FIELDS],
                    row.get("geometry_json", ""), row.get("source_row", ""),
                    *[as_bool(row.get(k), k == "not_project_survey_evidence") for k in BOOL_FIELDS]
                ])
                if len(batch) >= BATCH_SIZE:
                    flush()
            flush()
        # recount rows written to DB for reporting
        records = conn.execute("SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
        db_source_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT source_id, COUNT(*) FROM external_reference_records GROUP BY source_id")}
        db_preview_counts = {r[0]: r[1] or 0 for r in conn.execute(
            "SELECT source_id, SUM(is_preview_record) FROM external_reference_records GROUP BY source_id")}
        conn.execute("DELETE FROM external_reference_dataset_counts")
        for src in sources:
            sid = src["id"]
            conn.execute(
                "INSERT OR REPLACE INTO external_reference_dataset_counts "
                "(source_id, record_count, preview_records) VALUES (?,?,?)",
                (sid, db_source_counts.get(sid, 0), db_preview_counts.get(sid, 0)))
        conn.commit()
        source_reports = []
        for src in sources:
            sid = src["id"]
            source_reports.append({
                "source_id": sid,
                "access": src.get("access"),
                "access_status": src.get("access_status"),
                # Permission is never inferred from a successful import; only an
                # explicit manifest permission_status of "approved" approves it.
                "permission_status": ("approved" if src.get("permission_status") == "approved"
                                      else ("not_required" if not src.get("requires_permission")
                                            else "pending")),
                "commercial_use_allowed": src.get("commercial_use_allowed"),
                "source_rows": csv_source_counts.get(sid, 0),
                "database_rows": db_source_counts.get(sid, 0),
            })
        summary = {"database":str(db_path),"jsonl":str(jsonl_path),"datasets_registered":len(sources),"normalized_rows_seen":rows_seen,"rows_written":rows_written,"records_imported":records,"skipped_oversized_rows":skipped_large,"skipped_missing_ids":skipped_missing,"duplicate_record_ids":duplicate_record_ids,"preview_records":conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE is_preview_record=1").fetchone()[0],"project_survey_evidence_records":conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE not_project_survey_evidence=0").fetchone()[0],"per_source":source_reports}
        reports_dir = data_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "import_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary,indent=2))
    finally:
        conn.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
