"""Create two SYNTHETIC English NBW projects: 'flawed' (seeded defects) and
'clean' (none). All observations are synthetic. Times are computed from the
site's actual sunset so the timing checks see realistic data."""
import csv
import json
from datetime import timedelta
from pathlib import Path

from fieldproof import checks

LAT, LON = 52.0, -1.5  # fictional site in England
TZ = "Europe/London"
ROOT = Path(__file__).parent / "projects"
SEASONS = ["spring", "summer", "autumn"]

line = lambda x: {"type": "Feature", "properties": {},
                  "geometry": {"type": "LineString",
                               "coordinates": [[x, LAT], [x, LAT + .003]]}}
box = lambda x0, y0, x1, y1: {"type": "Feature", "properties": {},
                              "geometry": {"type": "Polygon",
                                           "coordinates": [[[x0, y0], [x1, y0],
                                                             [x1, y1], [x0, y1],
                                                             [x0, y0]]]}}
fc = lambda f: json.dumps({"type": "FeatureCollection", "features": f})
TRACK_XS = [.0005, .0012, .002, .0027]


def table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def hm(dt):
    return dt.strftime("%H:%M")


def survey_row(sid, day, early_walk=False, missing_equipment=False,
               missing_weather_end=False, missing_notes=False):
    """NBW timing per BCT 8.2.16: arrive before sunset, stationary observation,
    walking starts >=30 min after sunset."""
    from datetime import date as _date
    sun = checks.sunset(_date.fromisoformat(day), LAT, LON)
    walk_start = sun + timedelta(minutes=10 if early_walk else 45)
    row = dict(
        id=sid, survey_date=day, timezone=TZ,
        arrival_time=hm(sun - timedelta(minutes=40)),
        stationary_observation_start=hm(sun - timedelta(minutes=20)),
        stationary_observation_end=hm(sun + timedelta(minutes=5)),
        walk_start=hm(walk_start), walk_end=hm(walk_start + timedelta(minutes=90)),
        method="night-time bat walkover (NBW)",
        equipment="" if missing_equipment else
        "Elektopus UE-4000 full-spectrum detector, SM4 acoustic recorder",
        surveyor="A. Demo Ecologist",
        competence_notes="Bat Research and Conservation Grant licence holder",
        weather_start_temp_c="11", weather_start_wind_ms="2",
        weather_start_rain_mm="0",
        weather_end_temp_c="" if missing_weather_end else "11",
        weather_end_wind_ms="" if missing_weather_end else "3",
        weather_end_rain_mm="" if missing_weather_end else "0",
        weather_notes="dry, light wind" if not missing_notes else "",
        route_notes="predetermined route followed; GPS track recorded",
        acoustic_notes="recordings analysed in Kaleidoscope" if not missing_notes else "",
        deviation_notes="" if not early_walk else "")
    return row


def make(name, flawed, root=None):
    d = (root or ROOT) / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(json.dumps({
        "name": f"Synthetic English wind farm ({name}) — all data synthetic",
        "lat": LAT, "lon": LON, "jurisdiction": "England",
        "survey_type": "NBW", "timezone": TZ, "as_of": "2026-12-21",
        "required_seasons": SEASONS, "data_classification": "synthetic"}))
    ring = [[LON, LAT], [LON + .003, LAT], [LON + .003, LAT + .003],
            [LON, LAT + .003], [LON, LAT]]
    (d / "boundary.geojson").write_text(fc([box(*ring[0], *ring[2])]))
    # planned route: four segments; flawed project is missing the last track
    (d / "planned_route.geojson").write_text(fc([line(LON + x) for x in TRACK_XS]))
    track_xs = TRACK_XS[:3] if flawed else TRACK_XS
    (d / "survey_tracks.geojson").write_text(fc([line(LON + x) for x in track_xs]))
    # habitats along each planned segment
    (d / "habitats.geojson").write_text(fc([
        box(LON + x - .00015, LAT + .0008, LON + x + .00015, LAT + .0022)
        for x in TRACK_XS]))

    days = ["2026-04-22", "2026-06-24", "2026-10-14"]
    table(d / "surveys.csv", [
        survey_row("SV-1", days[0], early_walk=flawed),
        survey_row("SV-2", days[1], missing_equipment=flawed,
                   missing_weather_end=flawed, missing_notes=flawed),
        survey_row("SV-3", days[2])])

    obs = [
        dict(id="OBS-1", survey_id="SV-1", species="Pipistrellus pygmaeus",
             datetime=f"{days[0]}T21:00", lat=LAT + .001, lon=LON + .0006,
             uncertainty_m="10", photo=""),
        dict(id="OBS-2", survey_id="SV-1", species="Myotis daubentonii",
             datetime=f"{days[0]}T21:20", lat=LAT + .002, lon=LON + .0014,
             uncertainty_m="12", photo=""),
    ]
    if flawed:
        obs.append(dict(id="OBS-3", survey_id="SV-99",
                        species="Rhinolophus hipposideros",
                        datetime=f"{days[0]}T21:40", lat=LAT + .0015,
                        lon=LON + .0022, uncertainty_m="15", photo=""))
    else:
        obs.append(dict(id="OBS-3", survey_id="SV-2", species="Plecotus auritus",
                        datetime=f"{days[1]}T22:30", lat=LAT + .0025,
                        lon=LON + .0025, uncertainty_m="10", photo=""))
    table(d / "observations.csv", obs)

    text = (
        "# Bat survey summary\n\n"
        "## Survey design\n\n"
        "The survey objective was to assess bat activity on the development site. "
        "A predetermined route was walked during each visit along the planned "
        "walkover route, with a GPS track recorded.\n\n"
        "## Background\n\n"
        "A desk-based data search and review of historic records informed the "
        "survey design; no precedent bat roosts are recorded nearby.\n\n"
        "## Surveyor and equipment\n\n"
        "The surveyor's competence, experience and licence are documented in the "
        "survey records. A full-spectrum detector and acoustic recorder were "
        "used; weather conditions including temperature, wind and rain were "
        "recorded at the start and end of each visit.\n\n"
        "## Methods\n\n"
        "Each visit comprised arrival before sunset, a stationary observation "
        "period, then a walked transect beginning at least 30 minutes after "
        "sunset. A time-stamped observation narrative and acoustic recordings "
        "analysed in the laboratory form the basis of the records. Species were "
        "identified to species or genus where supported.\n\n"
        "## Findings\n\n"
        "Pipistrellus pygmaeus was recorded on site during SV-1 (OBS-1), and "
        "Myotis daubentonii was recorded during the same visit (OBS-2). "
        "All observations are synthetic test data.\n\n"
    )
    if flawed:
        text += (
            "No bats are present anywhere on the development site.\n\n"
            "The development will have no significant impact on bats.\n\n"
            "No bats were recorded during SV-2.\n\n"
            "Roost checks are logged as OBS-99.\n\n"
            "## Limitations\n\n"
            "Access was unrestricted and no methodological deviations arose.\n\n"
            "---\n# Appendix\n\n"
            "Field note: a horseshoe bat call was heard at 21:10 during SV-1; "
            "this was not entered into the observation dataset.\n")
    else:
        text += (
            "No bats were recorded during SV-3.\n\n"
            "Potential impacts will be assessed in the ecological impact "
            "assessment that follows this survey.\n\n"
            "## Limitations\n\n"
            "Access was unrestricted; weather remained suitable and no "
            "methodological deviations arose. Detection probability varies "
            "with weather and bat activity, so non-detections apply only to "
            "the surveyed periods.\n")
    (d / "report.md").write_text(text)

    # Expected results for the planted defects (flawed) — used by tests/evaluate
    manifest = {
        "project": name, "synthetic": True,
        "jurisdiction": "England", "survey_type": "NBW",
        "expected_rules": (["NBW-WALK-START", "NBW-DEVIATION-JUSTIFIED",
                            "NBW-DOC-EQUIPMENT", "NBW-WEATHER-RECORDED",
                            "GEO-ROUTE-DISCREPANCY", "INT-REF"] if flawed else []),
        "expected_constraints": ({
            "absolute_absence_verdict_not_supported": True,
            "impact_claim_not_supported": True,
            "non_detection_over_gaps_not_supported": True,
        } if flawed else {}),
        "note": "Walk starts 10 min after sunset (min 30); last planned route "
                "segment has no recorded track; SV-2 lacks equipment and end "
                "weather; OBS-3 links to missing SV-99; report cites missing "
                "OBS-99; absolute absence and unsupported impact claims." if flawed
                else "Internally consistent; must produce no findings."}
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2))


def main(root=None):
    root = root or ROOT
    make("flawed", True, root=root)
    make("clean", False, root=root)


if __name__ == "__main__":
    main()
    print("Created", ROOT)
