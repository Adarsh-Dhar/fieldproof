"""Create two SYNTHETIC projects: 'flawed' (seeded defects) and 'clean' (none)."""
import csv
import json
from pathlib import Path

LAT, LON = 21.0, 85.0
ROOT = Path(__file__).parent / "projects"
line = lambda x: {"type": "Feature", "properties": {},
                  "geometry": {"type": "LineString", "coordinates": [[x, LAT], [x, LAT + .003]]}}
fc = lambda f: json.dumps({"type": "FeatureCollection", "features": f})


def table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def make(name, flawed):
    d = ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(json.dumps({"name": f"Synthetic wind site ({name})", "lat": LAT,
                                    "lon": LON, "utc_offset": 5.5, "as_of": "2026-12-21"}))
    ring = [[LON, LAT], [LON + .003, LAT], [LON + .003, LAT + .003], [LON, LAT + .003], [LON, LAT]]
    (d / "boundary.geojson").write_text(fc([{"type": "Feature", "properties": {},
                                            "geometry": {"type": "Polygon", "coordinates": [ring]}}]))
    xs = [.0005] if flawed else [.0004, .0012, .0020, .0027]
    (d / "survey_tracks.geojson").write_text(fc([line(LON + x) for x in xs]))
    days = ["2026-06-10", "2026-10-14"] if flawed else ["2026-05-20", "2026-07-01", "2026-08-12"]
    table(d / "surveys.csv", [dict(id=f"SV-{i}", date=day, start="18:35", duration_min=150,
          method="walked transect", equipment="" if flawed and i == 2 else "full-spectrum detector",
          surveyor="Demo Surveyor", temp_c=24, wind_ms=2, rain_mm=0) for i, day in enumerate(days, 1)])
    species = ["Pipistrellus coromandra"] + (["Rhinolophus lepidus"] if flawed else [])
    table(d / "observations.csv", [dict(id=f"OBS-{i}", survey_id="SV-1", species=s,
          datetime=f"{days[0]}T19:{10 + i}", lat=LAT + .001, lon=LON + .0006, uncertainty_m=10, photo="")
          for i, s in enumerate(species, 1)])
    text = "# Bat survey summary\n\nPipistrellus coromandra was recorded on site (OBS-1).\n"
    if flawed:
        text += ("\nNo Rhinolophus bats use the site. The development will have no significant impact "
                 "on bats. Roost checks are logged as OBS-99.\n\n---\n# Appendix\n\n"
                 "Detector log: OBS-2 is a horseshoe bat call.\n")
    (d / "report.md").write_text(text)


if __name__ == "__main__":
    make("flawed", True)
    make("clean", False)
    print("Created", ROOT)
