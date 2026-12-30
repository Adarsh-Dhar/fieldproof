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


ATLAS_FILE = "atlas_open_data_files.zip!distributions.csv"


def test_atlas_is_distribution_summary_not_count():
    rec = bto.map_row(ATLAS_SRC,
                      {"speccode": "1", "grid": "HP40", "period": "1968-72",
                       "season": "B", "status": "Confirmed"},
                      ATLAS_FILE, 2, None, None)
    assert rec["record_kind"] == "distribution_summary"
    assert rec["quantity_type"] == "detection_or_distribution"
    # A detection flag must not become an animal count.
    assert rec["quantity"] in ("", None)
    assert rec["dataset_commercial_use_allowed"] == "false"
    assert rec["commercial_use_allowed"] == ""


def test_atlas_non_distribution_members_skipped():
    for member in ("species_lookup.csv", "grid_square_coordinates_lookup.csv",
                   "distribution_changes.csv",
                   "percent_benchmark_species_detected.csv"):
        rec = bto.map_row(ATLAS_SRC, {"speccode": "1"},
                          f"atlas_open_data_files.zip!{member}", 2, None, None)
        assert rec is None, member


def test_atlas_species_code_lookup(tmp_path):
    rawdir = tmp_path / "raw" / "bto_bird_atlas_2007_11"
    rawdir.mkdir(parents=True)
    (rawdir / "species_lookup.csv").write_text(
        "speccode,scientific_name,english_name\n"
        "1,Gavia stellata,Red-throated Diver\n")
    rec = bto.map_row(ATLAS_SRC,
                      {"speccode": "1", "grid": "HP40"},
                      ATLAS_FILE, 2, None, tmp_path)
    assert rec["scientific_name"] == "Gavia stellata"
    assert rec["common_name"] == "Red-throated Diver"


def test_atlas_species_lookup_inside_zip(tmp_path):
    import io
    import zipfile
    rawdir = tmp_path / "raw" / "bto_bird_atlas_2007_11"
    rawdir.mkdir(parents=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("species_lookup.csv",
                   "speccode,scientific_name\n2,Gavia arctica\n")
    (rawdir / "atlas_open_data_files.zip").write_bytes(buf.getvalue())
    rec = bto.map_row(ATLAS_SRC,
                      {"speccode": "2", "grid": "HP40"},
                      ATLAS_FILE, 2, None, tmp_path)
    assert rec["scientific_name"] == "Gavia arctica"


def test_atlas_n_tenkms_is_not_a_count():
    rec = bto.map_row(ATLAS_SRC,
                      {"speccode": "1", "grid": "HP40", "period": "1968-72",
                       "season": "B", "n_tenkms": "3", "status": "Confirmed"},
                      ATLAS_FILE, 2, None, None)
    assert rec["quantity"] == 3.0
    assert rec["quantity_type"] == "occupied_10km_squares"
    assert rec["event_date"] == "1968-72"
    assert rec["basis_of_record"] == "bird_atlas_breeding"


def test_webs_annual_is_survey_metric():
    rec = bto.map_row(WEBS_SRC,
                      {"SPECIES": "Anas platyrhynchos", "SEASON": "2024/25",
                       "PEAK_COUNT": "120", "SITE_TOTAL": "340"},
                      "webs.csv", 2, None, None)
    assert rec["record_kind"] == "survey_metric"
    assert rec["quantity_type"] == "annual_peak_count"
    assert rec["quantity"] not in ("", None)
    assert rec["event_date"] == "2024/25"
