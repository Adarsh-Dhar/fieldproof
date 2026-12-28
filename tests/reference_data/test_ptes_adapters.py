"""PTES adapters: NDMP monitoring vs NDD occurrences stay separate."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))

from adapters import ptes_dormouse, ptes_water_vole  # noqa: E402

NDMP = {"id": "ptes_dormouse_ndmp", "title": "NDMP", "provider": "PTES",
        "organism_groups": ["dormice"], "license": "PTES terms",
        "commercial_use_allowed": False}
NDD = {"id": "ptes_dormouse_ndd", "title": "NDD", "provider": "PTES",
       "organism_groups": ["dormice"], "license": "PTES terms",
       "commercial_use_allowed": False}
WV = {"id": "ptes_water_vole_monitoring", "title": "WVMP", "provider": "PTES",
      "organism_groups": ["water_voles"], "license": "PTES terms",
      "commercial_use_allowed": False}


def test_ndmp_is_monitoring_metric_with_effort():
    rec = ptes_dormouse.map_row(
        NDMP, {"SITE_ID": "ND-01", "DATE": "2019-09-10", "N_DORMICE": "4",
               "N_BOXES": "12", "SEASON": "autumn"},
        "ndmp.csv", 2, None, None)
    assert rec["record_kind"] == "survey_metric"
    assert rec["quantity_type"] == "dormouse_count_per_check"
    assert float(rec["quantity"]) == 4
    assert "boxes=12" in rec["sampling_effort"]
    assert "autumn" in rec["sampling_effort"]


def test_ndd_is_occurrence_not_metric():
    rec = ptes_dormouse.map_row(
        NDD, {"RECORD_ID": "NDD-9", "SCIENTIFIC_NAME": "Muscardinus avellanarius",
              "DATE": "2018-05-01", "EVIDENCE_TYPE": "chewed nut"},
        "ndd.csv", 2, None, None)
    assert rec["record_kind"] == "occurrence"
    assert rec["quantity_type"] == "occurrence"


def test_water_vole_negative_result_preserved():
    rec = ptes_water_vole.map_row(
        WV, {"SITE_ID": "WV-7", "TRANSECT_ID": "T1", "SURVEY_DATE": "2023-06-01",
             "TRANSECT_LENGTH_M": "500", "FIELD_SIGNS": "0",
             "RESULT": "absent"},
        "wv.csv", 2, None, None)
    assert rec["record_kind"] == "survey_metric"
    assert rec["quantity_type"] == "field_sign_count_per_transect"
    assert float(rec["quantity"]) == 0  # documented negative is kept
    assert rec["occurrence_status"] == "absent"
    assert "transect_m=500" in rec["sampling_effort"]
