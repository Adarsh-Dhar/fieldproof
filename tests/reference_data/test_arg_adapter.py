"""ARG UK Record Pool adapter: grid refs, verification, sensitivity."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))

from adapters import arg_record_pool  # noqa: E402

SRC = {
    "id": "arg_uk_record_pool",
    "title": "ARG UK Record Pool",
    "provider": "Amphibian and Reptile Groups of the UK",
    "organism_groups": ["amphibians", "reptiles"],
    "license": "CC BY-NC 4.0",
    "commercial_use_allowed": False,
    "requires_permission": True,
}


def _map(row):
    return arg_record_pool.map_row(SRC, row, "test.csv", 2, None, None)


def test_occurrence_with_grid_reference():
    rec = _map({
        "RECORD_ID": "RP-001",
        "SCIENTIFIC_NAME": "Vipera berus",
        "COMMON_NAME": "Adder",
        "DATE": "2020-06-15",
        "GRID_REF": "SP 5138",
        "VERIFICATION_STATUS": "verified",
        "SENSITIVE": "yes",
    })
    assert rec["record_kind"] == "occurrence"
    assert rec["quantity_type"] == "occurrence"
    assert rec["scientific_name"] == "Vipera berus"
    assert rec["verification_status"] == "verified"  # preserved, not promoted
    assert rec["spatial_resolution_m"] == 1000.0
    assert rec["grid_reference"] == "SP 5138"
    assert rec["latitude"] and rec["longitude"]
    assert rec["geometry_semantics"].startswith("os_grid_square_centroid")
    assert rec["record_confidentiality"] == "sensitive_species_generalised"
    raw = json.loads(rec["raw_properties_json"])
    assert raw["RECORD_ID"] == "RP-001"  # original fields preserved
    assert rec["not_project_survey_evidence"] is True


def test_missing_verification_stays_not_supplied():
    rec = _map({"RECORD_ID": "RP-002", "SCIENTIFIC_NAME": "Natrix natrix",
                "GRID_REF": "TQ 30"})
    assert rec["verification_status"] == "not_supplied_by_adapter"
    assert rec["spatial_resolution_m"] == 10000.0


def test_exact_coordinates_win_over_grid():
    rec = _map({"RECORD_ID": "RP-003", "SCIENTIFIC_NAME": "Zootoca vivipara",
                "LATITUDE": "50.9", "LONGITUDE": "-1.4",
                "GRID_REF": "SP 5138"})
    assert float(rec["latitude"]) == 50.9
    assert rec["spatial_resolution_m"] != 1000.0 or rec["grid_reference"] == "SP 5138"


def test_dataset_commercial_flag_stays_dataset_scoped():
    rec = _map({"RECORD_ID": "RP-004", "SCIENTIFIC_NAME": "Anguis fragilis"})
    assert rec["dataset_commercial_use_allowed"] == "false"
    assert rec["commercial_use_allowed"] == ""
    assert rec["commercial_use_provenance"] == ""


def test_original_source_row_marker_is_used_and_removed():
    rec = _map({
        "RECORD_ID": "RP-005",
        "SCIENTIFIC_NAME": "Natrix natrix",
        "_fieldproof_original_source_row": "12345",
    })
    assert rec["source_row"] == 12345
    raw = json.loads(rec["raw_properties_json"])
    assert "_fieldproof_original_source_row" not in raw
