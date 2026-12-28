"""UKBMS adapters: site indices are relative abundance, not counts."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))

from adapters import ukbms  # noqa: E402

SITE_SRC = {
    "id": "ukbms_site_indices_2024", "title": "UKBMS Site Indices 2024",
    "provider": "UKBMS / UKCEH / EIDC",
    "organism_groups": ["butterflies", "insects"],
    "license": "OGL - UKBMS", "commercial_use_allowed": True,
}
LOC_SRC = {
    "id": "ukbms_site_locations_2024", "title": "UKBMS Site Locations 2024",
    "provider": "UKBMS / UKCEH / EIDC",
    "organism_groups": ["butterflies", "insects"],
    "license": "OGL - UKBMS", "commercial_use_allowed": True,
}


def test_site_index_is_relative_abundance_metric():
    rec = ukbms.map_row(SITE_SRC,
                        {"SPECIES": "Vanessa atalanta", "INDEX_VALUE": "1.24",
                         "YEAR": "2024", "SITE_ID": "S001"},
                        "indices.csv", 2, None, None)
    assert rec["record_kind"] == "survey_metric"
    assert rec["quantity_type"] == "relative_abundance_index"
    assert float(rec["quantity"]) == 1.24


def test_site_location_is_monitoring_site():
    rec = ukbms.map_row(LOC_SRC,
                        {"SITE_ID": "S001", "SITE_NAME": "Meadow transect",
                         "TRANSECT_LENGTH_M": "500"},
                        "sites.csv", 2, None, None)
    assert rec["record_kind"] == "monitoring_site"


def test_darwin_core_occurrence_stays_occurrence():
    src = {"id": "ukbms_butterfly_occurrence_records", "title": "UKBMS DwCA",
           "provider": "UKBMS via GBIF", "organism_groups": ["butterflies"],
           "license": "CC BY 4.0"}
    rec = ukbms.map_row(src,
                        {"occurrenceID": "x1", "scientificName": "Aglais io",
                         "eventDate": "2020-07-01", "decimalLatitude": "52.1",
                         "decimalLongitude": "-1.2", "organismQuantity": "3",
                         "organismQuantityType": "individuals"},
                        "occurrence.txt", 2, None, None)
    assert rec["record_kind"] == "occurrence"
    assert rec["quantity_type"] == "individuals"
    assert rec["scientific_name"] == "Aglais io"
