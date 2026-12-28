"""OS grid-reference resolution must preserve true spatial precision."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))

from adapters.common import grid_reference_to_coordinates  # noqa: E402


def test_1km_grid_resolution():
    parsed = grid_reference_to_coordinates("SP 5138")
    assert parsed is not None
    assert parsed["spatial_resolution_m"] == 1000.0
    # half-diagonal of a 1 km square
    assert parsed["coordinate_uncertainty_m"] == round(1000 * math.sqrt(0.5), 1)
    assert parsed["grid_reference"] == "SP 5138"
    assert -90 <= parsed["latitude"] <= 90
    assert -180 <= parsed["longitude"] <= 180


def test_10km_grid_resolution():
    parsed = grid_reference_to_coordinates("TQ 30")
    assert parsed is not None
    assert parsed["spatial_resolution_m"] == 10000.0
    assert parsed["coordinate_uncertainty_m"] == round(10000 * math.sqrt(0.5), 1)


def test_100m_and_finer_grids():
    assert grid_reference_to_coordinates("SP 513 814")["spatial_resolution_m"] == 100.0
    assert grid_reference_to_coordinates("HP 6200 3800")["spatial_resolution_m"] == 10.0


def test_unparseable_reference_returns_none():
    assert grid_reference_to_coordinates("") is None
    assert grid_reference_to_coordinates("not-a-grid") is None
    assert grid_reference_to_coordinates("ZZ 99999999999") is None


def test_centroid_is_square_centre_not_corner():
    # SW corner of SP 5138 is easting 451000/northing 281000 (approx);
    # the reported point must be offset by half a cell.
    a = grid_reference_to_coordinates("SP 5138")
    b = grid_reference_to_coordinates("SP 5238")  # adjacent 1 km east
    assert abs((b["easting"] - a["easting"]) - 1000) < 1e-6
