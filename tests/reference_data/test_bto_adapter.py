"""BTO adapters: atlas = distribution summary, WeBS = survey metrics."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))

from adapters import bto  # noqa: E402

ATLAS_SRC = {
    "id": "bto_bird_atlas_2007_11", "title": "BTO Bird Atlas",
    "provider": "British Trust for Ornithology",
    "organism_groups": ["birds"], "license": "CC BY-NC 4.0",
    "commercial_use_allowed": False,
}
WEBS_SRC = {
    "id": "bto_webs_public_annual_summary", "title": "WeBS annual",
    "provider": "British Trust for Ornithology",
    "organism_groups": ["birds", "waterbirds"],
    "license": "OGL", "commercial_use_allowed": True,
}


def test_atlas_is_distribution_summary_not_count():
    rec = bto.map_row(ATLAS_SRC,
                      {"SPECIES_CODE": "ABBO", "GRID_REF": "SP 5138",
                       "PERIOD": "2007-2011", "DETECTION": "1"},
                      "atlas.csv", 2, None, None)
    assert rec["record_kind"] == "distribution_summary"
    assert rec["quantity_type"] == "detection_or_distribution"
    # A detection flag must not become an animal count.
    assert rec["quantity"] in ("", None)
    assert rec["commercial_use_allowed"] == "false"


def test_atlas_species_code_lookup(tmp_path):
    rawdir = tmp_path / "raw" / "bto_bird_atlas_2007_11"
    rawdir.mkdir(parents=True)
    (rawdir / "species_lookup.csv").write_text(
        "SPECIES_CODE,SCIENTIFIC_NAME\nABBO,Alauda arvensis\n")
    rec = bto.map_row(ATLAS_SRC,
                      {"SPECIES_CODE": "ABBO", "GRID_REF": "SP 5138"},
                      "atlas.csv", 2, None, tmp_path)
    assert rec["scientific_name"] == "Alauda arvensis"


def test_webs_annual_is_survey_metric():
    rec = bto.map_row(WEBS_SRC,
                      {"SPECIES": "Anas platyrhynchos", "SEASON": "2024/25",
                       "PEAK_COUNT": "120", "SITE_TOTAL": "340"},
                      "webs.csv", 2, None, None)
    assert rec["record_kind"] == "survey_metric"
    assert rec["quantity_type"] == "annual_peak_count"
    assert rec["quantity"] not in ("", None)
    assert rec["event_date"] == "2024/25"
