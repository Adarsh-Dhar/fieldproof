#!/usr/bin/env python3
"""Check synthetic coordinate-bearing privacy fixtures using FieldProof's scanner."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
# Run from the FieldProof source root, set FIELDPROOF_SOURCE, or keep the
# source checkout beside the test pack.
candidates = [
    Path.cwd(),
    Path(__import__("os").environ.get("FIELDPROOF_SOURCE", "/nonexistent")),
    ROOT.parent / "fieldproof-main",
]
for candidate in candidates:
    if (candidate / "fieldproof").is_dir():
        sys.path.insert(0, str(candidate.resolve()))
        break
try:
    from fieldproof.geo_privacy import file_may_contain_coordinates
except Exception as exc:
    print("Could not import FieldProof privacy scanner.")
    print(f"Run from the FieldProof source root with its dependencies installed: {exc}")
    raise SystemExit(2)
folder = ROOT / "test-inputs" / "privacy"
expected = {
    "coordinate_bearing_survey_excerpt.pdf": True,
    "coordinate_bearing_notes.docx": True,
    "synthetic_location.gpx": True,
    "synthetic_location.kml": True,
    "synthetic_location.kmz": True,
    "photo_with_gps_exif.jpg": True,
    "photo_without_gps.jpg": False,
}
failures = 0
for filename, wanted in expected.items():
    path = folder / filename
    actual = file_may_contain_coordinates(path, path.suffix)
    ok = actual is wanted
    print(f"{'PASS' if ok else 'FAIL'}  {filename}: expected {wanted}, got {actual}")
    failures += not ok
print(f"Result: {len(expected)-failures}/{len(expected)} expected privacy scan outcomes")
raise SystemExit(1 if failures else 0)
