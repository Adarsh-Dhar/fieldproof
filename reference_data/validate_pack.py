#!/usr/bin/env python3
"""Validate the FieldProof biodiversity reference-data starter pack."""
from __future__ import annotations
import csv, json, os, sqlite3
from pathlib import Path
HERE=Path(__file__).resolve().parent
DATA_DIR=Path(os.getenv("FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def main():
    manifest=json.loads((HERE/"sources.json").read_text(encoding="utf-8"))
    sources=manifest["sources"]
    ids=[s["id"] for s in sources]
    assert len(ids)==len(set(ids)), "Duplicate source IDs"
    assert len(sources)>=1, "No sources registered"
    records_path=DATA_DIR/"normalized"/"reference_records.csv"
    assert records_path.exists(), "Normalized CSV missing"
    with records_path.open("r",encoding="utf-8-sig",newline="") as f:
        records=list(csv.DictReader(f))
    known=set(ids)
    for r in records:
        assert r["source_id"] in known, f"Unknown source ID: {r['source_id']}"
        assert r["not_project_survey_evidence"].lower() in ("true","1","yes"), f"Project evidence flag missing: {r['record_id']}"
        for col,lo,hi in (("latitude",-90,90),("longitude",-180,180)):
            if r.get(col):
                v=float(r[col]); assert lo<=v<=hi, f"Invalid {col} on {r['record_id']}"
    db=Path(os.getenv("FIELDPROOF_REFERENCE_DB", str(DATA_DIR/"fieldproof_reference_data.sqlite")))
    assert db.exists(), "SQLite file missing; run import_into_sqlite.py"
    conn=sqlite3.connect(db)
    try:
        source_count=conn.execute("SELECT COUNT(*) FROM external_reference_datasets").fetchone()[0]
        record_count=conn.execute("SELECT COUNT(*) FROM external_reference_records").fetchone()[0]
        unsafe_count=conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE not_project_survey_evidence<>1").fetchone()[0]
        preview_count=conn.execute("SELECT COUNT(*) FROM external_reference_records WHERE is_preview_record=1").fetchone()[0]
    finally: conn.close()
    assert source_count==len(sources), f"Database has {source_count} source rows; expected {len(sources)}"
    assert record_count==len(records), f"Database has {record_count} records; CSV has {len(records)}"
    assert unsafe_count==0, "Found external reference data incorrectly tagged as project evidence"
    result={"status":"passed","registered_sources":source_count,"normalized_records":record_count,"preview_records":preview_count,"project_survey_evidence_misclassified":unsafe_count,"note":"A valid starter pack can contain source definitions without bundled raw files. Check download_report.json after fetching datasets."}
    reports_dir=DATA_DIR/"reports"; reports_dir.mkdir(parents=True,exist_ok=True)
    (reports_dir/"validation_report.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))

if __name__=="__main__": main()
