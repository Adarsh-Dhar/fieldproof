"""End-to-end normalise -> import -> per-source reporting on tiny fixtures."""
import csv
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "reference_data"
sys.path.insert(0, str(PACK))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, PACK / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDPROOF_REFERENCE_DATA_DIR", str(tmp_path))
    return tmp_path


def _write_source_csv(data_dir, source_id, rows):
    d = data_dir / "raw" / source_id
    d.mkdir(parents=True, exist_ok=True)
    path = d / "records.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return path


def test_arg_source_end_to_end(data_dir):
    norm = _load("normalize_sources")
    imp = _load("import_into_sqlite")

    _write_source_csv(data_dir, "arg_uk_record_pool", [{
        "RECORD_ID": "RP-1", "SCIENTIFIC_NAME": "Vipera berus",
        "COMMON_NAME": "Adder", "DATE": "2021-05-01", "GRID_REF": "SP 5138",
        "VERIFICATION_STATUS": "verified",
    }])
    # Only normalise/import the ARG source; other manifest sources have no data.
    monkeypatch_argv = ["normalize_sources.py", "--source", "arg_uk_record_pool"]
    sys.argv = monkeypatch_argv
    assert norm.main() == 0

    out = data_dir / "normalized" / "reference_records.csv"
    rows = list(csv.DictReader(out.open()))
    assert len(rows) == 1
    rec = rows[0]
    assert rec["record_kind"] == "occurrence"
    assert rec["grid_reference"] == "SP 5138"
    assert rec["spatial_resolution_m"] == "1000.0"
    assert rec["verification_status"] == "verified"
    assert rec["not_project_survey_evidence"] == "True"

    db_path = data_dir / "ref.db"
    sys.argv = ["import_into_sqlite.py", "--csv", str(out),
                "--db", str(db_path), "--jsonl", str(data_dir / "r.jsonl")]
    assert imp.main() == 0
    conn = sqlite3.connect(db_path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(external_reference_records)")}
    assert {"spatial_resolution_m", "grid_reference", "record_confidentiality",
            "access_permission_ref", "commercial_use_allowed"} <= cols
    row = conn.execute("SELECT record_kind, spatial_resolution_m, grid_reference "
                       "FROM external_reference_records").fetchone()
    assert row[0] == "occurrence" and row[1] == 1000.0 and row[2] == "SP 5138"
    summary = json.loads((data_dir / "reports" / "import_summary.json").read_text())
    per = {s["source_id"]: s for s in summary["per_source"]}
    assert per["arg_uk_record_pool"]["database_rows"] == 1
    assert per["arg_uk_record_pool"]["commercial_use_allowed"] is False
    conn.close()


def test_generic_source_still_works(data_dir):
    norm = _load("normalize_sources")
    _write_source_csv(data_dir, "ukbms_site_indices_2024", [{
        "SPECIES": "Aglais io", "INDEX_VALUE": "0.8", "YEAR": "2024",
        "SITE_ID": "S9",
    }])
    sys.argv = ["normalize_sources.py", "--source", "ukbms_site_indices_2024"]
    assert norm.main() == 0
    rows = list(csv.DictReader(
        (data_dir / "normalized" / "reference_records.csv").open()))
    assert len(rows) == 1
    assert rows[0]["record_kind"] == "survey_metric"
    assert rows[0]["quantity_type"] == "relative_abundance_index"


def test_verification_status_from_source(data_dir):
    norm = _load("normalize_sources")
    _write_source_csv(data_dir, "environment_agency_freshwater_fish_sites", [{
        "id": "FS1", "VERIFICATION_STATUS": "provider_checked",
    }])
    sys.argv = ["normalize_sources.py",
                "--source", "environment_agency_freshwater_fish_sites"]
    assert norm.main() == 0
    rows = list(csv.DictReader(
        (data_dir / "normalized" / "reference_records.csv").open()))
    assert rows[0]["verification_status"] == "provider_checked"


def test_arg_source_row_limit_overrides_global_cap(data_dir):
    norm = _load("normalize_sources")
    _write_source_csv(data_dir, "arg_uk_record_pool", [
        {"RECORD_ID": f"RP-{i}", "SCIENTIFIC_NAME": "Natrix natrix",
         "DATE": f"2020-01-0{i}"}
        for i in range(1, 4)
    ])
    _write_source_csv(data_dir, "ukbms_site_indices_2024", [
        {"SITE_ID": f"S{i}", "SPECIES": "Aglais io",
         "INDEX_VALUE": "0.8", "YEAR": "2024"}
        for i in range(1, 4)
    ])
    sys.argv = ["normalize_sources.py",
                "--source", "arg_uk_record_pool",
                "--source", "ukbms_site_indices_2024",
                "--max-rows-per-source", "1"]
    assert norm.main() == 0

    rows = list(csv.DictReader(
        (data_dir / "normalized" / "reference_records.csv").open()))
    by_source = {}
    for row in rows:
        by_source[row["source_id"]] = by_source.get(row["source_id"], 0) + 1
    assert by_source == {
        "arg_uk_record_pool": 3,
        "ukbms_site_indices_2024": 1,
    }
    report = json.loads(
        (data_dir / "reports" / "normalization_report.json").read_text())
    assert report["rows_by_source"]["arg_uk_record_pool"]["rows_capped"] is False
    assert report["rows_by_source"]["ukbms_site_indices_2024"]["rows_capped"] is True
