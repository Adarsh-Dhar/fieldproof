#!/usr/bin/env python3
"""Validate the synthetic Oakridge Meadow test fixtures without starting an audit."""
from __future__ import annotations
import csv, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "boundary.geojson", "habitats.geojson", "observations.csv",
    "planned_route.geojson", "report.md", "survey_tracks.geojson", "surveys.csv",
}

def load_csv(path: Path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames or [], list(reader)

def load_geojson(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def point_in_ring(x, y, ring):
    inside = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-30) + x1):
            inside = not inside
    return inside

def point_in_polygon(x, y, geometry):
    coords = geometry.get("coordinates", [])
    if not coords or not point_in_ring(x, y, coords[0]):
        return False
    return not any(point_in_ring(x, y, ring) for ring in coords[1:])

def boundary_geometry(root: Path):
    data = load_geojson(root / "boundary.geojson")
    feature = data["features"][0]
    return feature["geometry"]

def validate_dataset(name: str, expect_flawed: bool):
    folder = ROOT / "test-inputs" / name
    errors, notes = [], []
    present = {p.name for p in folder.iterdir() if p.is_file()}
    if present != REQUIRED:
        errors.append(f"{name}: expected exactly {sorted(REQUIRED)}, found {sorted(present)}")
    for filename in ("boundary.geojson", "habitats.geojson", "planned_route.geojson", "survey_tracks.geojson"):
        try:
            load_geojson(folder / filename)
        except Exception as exc:
            errors.append(f"{name}/{filename}: invalid JSON/GeoJSON: {exc}")
    try:
        _, surveys = load_csv(folder / "surveys.csv")
        _, observations = load_csv(folder / "observations.csv")
        ids = {row.get("id", "") for row in surveys}
        missing_refs = sorted({row.get("survey_id", "") for row in observations} - ids)
        missing_refs = [x for x in missing_refs if x]
        sv2 = next((r for r in surveys if r.get("id") == "SV-2"), None)
        end_weather_missing = bool(sv2 and any(not (sv2.get(k) or "").strip() for k in (
            "weather_end_temp_c", "weather_end_wind_ms", "weather_end_rain_mm")))
        points = []
        for row in observations:
            try:
                points.append((row["id"], float(row["lon"]), float(row["lat"])))
            except Exception:
                errors.append(f"{name}: invalid coordinate values in observation {row.get('id')}")
        geometry = boundary_geometry(folder)
        outside = [oid for oid, x, y in points if not point_in_polygon(x, y, geometry)]
        report = (folder / "report.md").read_text(encoding="utf-8")
        if expect_flawed:
            if "SV-99" not in missing_refs:
                errors.append("flawed: expected OBS-3 to reference unknown SV-99")
            if not end_weather_missing:
                errors.append("flawed: expected SV-2 end-weather fields to be empty")
            if "OBS-99" not in report:
                errors.append("flawed: expected report to reference missing OBS-99")
            if not outside:
                errors.append("flawed: expected at least one observation outside the boundary")
            if not any(term in report.lower() for term in ("no bats are present", "completely devoid")):
                errors.append("flawed: expected absolute-absence wording")
            notes.append(f"flawed defects detected: missing survey refs={missing_refs}; missing end weather={end_weather_missing}; outside observations={outside}; OBS-99 mentioned={('OBS-99' in report)}")
        else:
            if missing_refs:
                errors.append(f"good: unexpected missing survey references: {missing_refs}")
            if end_weather_missing:
                errors.append("good: unexpected missing SV-2 end weather")
            if outside:
                errors.append(f"good: unexpected observations outside boundary: {outside}")
            if "OBS-99" in report:
                errors.append("good: unexpected missing OBS-99 reference")
            notes.append(f"good control: {len(surveys)} survey rows, {len(observations)} observations, all observation coordinates within boundary")
    except Exception as exc:
        errors.append(f"{name}: dataset validation failed: {exc}")
    return errors, notes

def main():
    errors, notes = [], []
    for name, flawed in (("good", False), ("flawed", True)):
        e, n = validate_dataset(name, flawed)
        errors.extend(e); notes.extend(n)
    # Verify intentionally invalid edge-case fixtures are genuinely malformed.
    edge = ROOT / "test-inputs" / "edge-cases"
    try:
        load_geojson(edge / "invalid_json.geojson")
        errors.append("edge-case invalid_json.geojson: expected JSON parse error was not found")
    except Exception:
        notes.append("edge-case correctly invalid: invalid_json.geojson")
    try:
        bad = load_geojson(edge / "invalid_boundary_unclosed.geojson")
        ring = bad["features"][0]["geometry"]["coordinates"][0]
        if len(ring) < 4 or ring[0] == ring[-1]:
            errors.append("edge-case invalid_boundary_unclosed.geojson: ring is valid or not the expected test fixture")
        else:
            notes.append("edge-case correctly invalid: polygon ring is not closed")
    except Exception as exc:
        notes.append(f"edge-case correctly invalid: invalid_boundary_unclosed.geojson ({exc})")
    try:
        fields, rows = load_csv(edge / "invalid_timestamp_observations.csv")
        dt_field = next((x for x in fields if x.lower() in ("datetime", "timestamp", "date_time")), None)
        invalid_values = []
        from datetime import datetime
        for row in rows:
            value = (row.get(dt_field) or "").strip() if dt_field else ""
            if not value:
                continue
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                invalid_values.append(value)
        if not dt_field or not invalid_values:
            errors.append("edge-case invalid_timestamp_observations.csv: expected an unparseable timestamp")
        else:
            notes.append(f"edge-case contains intentionally invalid timestamp: {invalid_values[0]}")
    except Exception as exc:
        errors.append(f"edge-case timestamp CSV malformed unexpectedly: {exc}")
    try:
        geo = load_geojson(edge / "invalid_coordinates.geojson")
        coords = geo["features"][0]["geometry"]["coordinates"]
        if not (isinstance(coords[0], (int, float)) and abs(coords[0]) > 180):
            errors.append("edge-case invalid_coordinates.geojson: expected out-of-range longitude missing")
        else:
            notes.append("edge-case contains out-of-range longitude")
    except Exception as exc:
        errors.append(f"edge-case invalid_coordinates.geojson unexpected parse error: {exc}")
    print("FieldProof synthetic input validation")
    for note in notes:
        print(f"PASS  {note}")
    for error in errors:
        print(f"FAIL  {error}")
    print(f"Result: {len(notes)} checks passed; {len(errors)} failures")
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
