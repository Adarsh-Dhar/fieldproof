"""The deterministic checks. These results cannot be changed by any model.

Scope: England night-time bat walkover (NBW) surveys, audited against the
Bat Conservation Trust "Bat Surveys for Professional Ecologists" 4th edition
(amended 25 March 2024). No invented thresholds: guidance conditions are
checked where the data permit, everything else is flagged for ecologist
assessment rather than silently passed or failed.
"""
import hashlib
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import transform, unary_union

from . import config, store
from .ingest import records

LONDON = ZoneInfo(config.TIMEZONE)
TIMING_RULES = {"NBW-ARRIVAL-SUNSET", "NBW-STATIONARY-OBS", "NBW-WALK-START",
                "NBW-WALK-END", "NBW-CHRONOLOGY", "NBW-DEVIATION-JUSTIFIED"}

# UK bat taxa recognised for the taxonomic sanity check. A match here is a
# plausibility check only; it never proves a field identification.
UK_BAT_GENERA = {"pipistrellus", "nyctalus", "eptesicus", "myotis", "plecotus",
                 "rhinolophus", "barbastella", "vespertilio", "miniopterus"}
UK_BAT_SPECIES = {
    "pipistrellus pipistrellus", "pipistrellus pygmaeus", "pipistrellus nathusii",
    "nyctalus leisleri", "nyctalus noctula", "eptesicus serotinus",
    "eptesicus nilssonii", "myotis daubentonii", "myotis brandtii",
    "myotis nattereri", "myotis mystacinus", "plecotus auritus",
    "plecotus austriacus", "rhinolophus ferrumequinum", "rhinolophus hipposideros",
    "rhinolophus euryale", "barbastella barbastellus",
}

SEASONS = {3: "spring", 4: "spring", 5: "spring",
           6: "summer", 7: "summer", 8: "summer",
           9: "autumn", 10: "autumn", 11: "autumn"}


def rulebook() -> dict:
    return yaml.safe_load(config.RULEBOOK.read_text())


def rules() -> list:
    return rulebook()["rules"]


def get_rule(rule_id: str) -> dict:
    return next((r for r in rules() if r["id"] == rule_id), {"error": "unknown rule"})


_RULE_TITLES = None


def rule_title(rule_id: str) -> str:
    """Human-readable title for a rule id ('' when unknown)."""
    global _RULE_TITLES
    if _RULE_TITLES is None:
        from .surveys.registry import MODULES
        from .surveys.rulebooks import load_rulebook
        titles = {}
        # NBW is first, so its wording wins for shared ids.
        for module_id in MODULES:
            for r in load_rulebook(module_id)["rules"]:
                titles.setdefault(r.get("id"), r.get("title", ""))
        _RULE_TITLES = titles
    return _RULE_TITLES.get(rule_id, "")


def params(rule_id: str) -> dict:
    return get_rule(rule_id).get("params") or {}


def finding(node, rule, subject, severity, message, evidence=(), status="failed") -> dict:
    fid = "F-" + hashlib.sha1(f"{node}|{rule}|{subject}".encode()).hexdigest()[:8]
    return {"id": fid, "node": node, "rule": rule, "rule_title": rule_title(rule),
            "subject": subject, "severity": severity,
            "status": status, "message": message, "evidence": list(evidence)}


def unknown(node, rule, subject, message, evidence=()):
    return finding(node, rule, subject, "high", message, evidence, status="unknown")


def notrun(node, rule, subject, message, evidence=()):
    return finding(node, rule, subject, "high", message, evidence, status="not_run")


def nodoc(node, rule, subject, severity, message, evidence=()):
    return finding(node, rule, subject, severity, message, evidence, status="not_recorded")


def review(node, rule, subject, severity, message, evidence=()):
    return finding(node, rule, subject, severity, message, evidence, status="review_required")


def number(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _crs_epsg(geom) -> int:
    """UTM zone for a WGS84 geometry's centroid."""
    c = geom.centroid
    return (32600 if c.y >= 0 else 32700) + int((c.x + 180) // 6) + 1


def _projector(geom):
    """Transformer from WGS84 to the metric UTM CRS of `geom`'s location.

    All geometries in one comparison must share this transformer: projecting
    planned and recorded routes separately can put them in different CRS.
    """
    t = Transformer.from_crs(4326, _crs_epsg(geom), always_xy=True)
    return lambda g: transform(t.transform, g)


def sunset(day: date, lat: float, lon: float) -> datetime:
    """NOAA approximation in UTC, returned as an aware Europe/London datetime.

    Accurate to a few minutes; not valid in polar day or night. The London
    timezone handles GMT/BST daylight-saving automatically.
    """
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    p = math.radians(lat)
    h = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(p) * math.cos(dec))
                               - math.tan(p) * math.tan(dec)))
    minutes_utc = 720 - 4 * (lon - h) - eq
    utc = datetime.combine(day, time.min, tzinfo=timezone.utc) + timedelta(minutes=minutes_utc)
    # Minute precision: survey times are recorded to the minute, and arrival
    # exactly at sunset must compare equal (and therefore fail).
    return utc.astimezone(LONDON).replace(second=0, microsecond=0)


def sunrise(day: date, lat: float, lon: float) -> datetime:
    """NOAA approximation in UTC, returned as an aware Europe/London datetime.

    Companion to ``sunset``: same accuracy limits (a few minutes; not valid
    in polar day or night). Used to reconcile recorded sunrise times for
    modules whose protocols are sunrise-relative.
    """
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    p = math.radians(lat)
    h = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(p) * math.cos(dec))
                               - math.tan(p) * math.tan(dec)))
    minutes_utc = 720 - 4 * (lon + h) - eq
    utc = datetime.combine(day, time.min, tzinfo=timezone.utc) + timedelta(minutes=minutes_utc)
    return utc.astimezone(LONDON).replace(second=0, microsecond=0)


def _date(value):
    """Parse a complete ISO calendar date; reject partial or malformed input."""
    return date.fromisoformat(str(value).strip())


def _hm(value):
    """Parse 'HH:MM' or 'HH:MM:SS' into a time; reject anything else."""
    parts = str(value).strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError("not a HH:MM[:SS] time")
    return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) == 3 else 0)


def local_dt(day: date, hhmm: str, tzname: str) -> datetime:
    """Combine a survey-local date and HH:MM[:SS] in `tzname`.

    Raises ValueError for unknown timezones, malformed times, and local times
    that do not exist (spring-forward gap) or are ambiguous (fall-back fold).
    """
    try:
        tz = ZoneInfo(tzname or config.TIMEZONE)
    except ZoneInfoNotFoundError:
        raise ValueError(f"unknown timezone {tzname!r}")
    naive = datetime.combine(day, _hm(hhmm))
    aware = naive.replace(tzinfo=tz)
    roundtrip = aware.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None)
    if roundtrip != naive:
        raise ValueError(f"{hhmm} does not exist in {tzname} on {day}")
    if aware.replace(fold=1).utcoffset() != aware.utcoffset():
        raise ValueError(f"{hhmm} is ambiguous in {tzname} on {day}")
    return aware


def obs_dt(value: str) -> datetime:
    """Parse an observation timestamp; naive values are Europe/London local.

    The result is always timezone-aware; callers convert to the survey's local
    timezone before comparing calendar dates.
    """
    dt = datetime.fromisoformat(str(value).strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LONDON)
    return dt


def _season(day: date) -> str:
    return SEASONS.get(day.month, "winter")


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)


# ---------------------------------------------------------------- coverage --

SUPPORTED_GEOM_TYPES = {"Point", "MultiPoint", "LineString", "MultiLineString",
                        "Polygon", "MultiPolygon"}


def _valid_geoms(data, rule_id, name, node, out) -> list:
    """Shape every feature; flag invalid/empty/unsupported geometry.

    Never raises on malformed GeoJSON — a bad file produces findings, not a
    crashed audit. Returns shapely geometries in WGS84.
    """
    geoms = []
    if not isinstance(data, dict):
        out.append(finding(node, rule_id, name, "high",
                           f"{name}: GeoJSON content is not a JSON object",
                           [f"GEO-{name}"]))
        return geoms
    feats = data.get("features")
    if data.get("type") != "FeatureCollection" or not isinstance(feats, list) or not feats:
        out.append(finding(node, rule_id, name, "high",
                           f"{name}: not a usable FeatureCollection", [f"GEO-{name}"]))
        return geoms
    for i, f in enumerate(feats):
        geom = f.get("geometry") if isinstance(f, dict) else None
        if not isinstance(geom, dict) or not geom.get("type"):
            out.append(finding(node, rule_id, f"{name}[{i}]", "medium",
                               f"{name} feature {i}: missing geometry",
                               [f"GEO-{name}"]))
            continue
        if geom["type"] == "GeometryCollection" or \
                geom["type"] not in SUPPORTED_GEOM_TYPES:
            out.append(finding(node, rule_id, f"{name}[{i}]", "medium",
                               f"{name} feature {i}: unsupported geometry type "
                               f"{geom['type']!r}", [f"GEO-{name}"]))
            continue
        try:
            g = shape(geom)
        except Exception as e:
            out.append(finding(node, rule_id, f"{name}[{i}]", "medium",
                               f"{name} feature {i}: unreadable geometry ({e})",
                               [f"GEO-{name}"]))
            continue
        if g.is_empty or not g.is_valid:
            out.append(finding(node, rule_id, f"{name}[{i}]", "medium",
                               f"{name} feature {i}: empty or invalid geometry",
                               [f"GEO-{name}"]))
            continue
        geoms.append(g)
    return geoms


def coverage(run: str) -> list[dict]:
    """Geographical and evidence checks. No 'percentage of site covered' metric:
    NBW walkovers are responsive surveys and cannot be scored as areal coverage."""
    out, geo = [], store.get(run, "meta", "geo") or {}
    obs = records(run, "observation")
    tol = params("GEO-ROUTE-DISCREPANCY").get("track_tolerance_m", 25)

    parsed = {}
    for name, rule_id in (("boundary", "GEO-BOUNDARY-VALID"),
                          ("report_boundary", "GEO-BOUNDARY-VALID"),
                          ("planned_route", "GEO-PLANNED-ROUTE"),
                          ("survey_tracks", "GEO-TRACK-RECORDED"),
                          ("habitats", "GEO-HABITAT-COVERAGE")):
        data = geo.get(name)
        if data is None:
            if name in ("boundary", "survey_tracks", "planned_route"):
                out.append(nodoc("coverage", rule_id, name, "medium",
                                 f"{name}.geojson is missing"))
            continue
        parsed[name] = _valid_geoms(data, rule_id, name, "coverage", out)

    # One shared metric CRS for every spatial comparison. The UTM zone is
    # derived from the project boundary when present, otherwise from the
    # combined geometry, so planned and recorded routes can never be measured
    # in different projected coordinate systems.
    all_geoms = [g for gs in parsed.values() for g in gs]
    frame_ll = (unary_union(parsed["boundary"]) if parsed.get("boundary")
                else unary_union(all_geoms) if all_geoms else None)
    site_m = recorded_m = planned_m = report_m = None
    to_m = to_ll = None
    utm_epsg = None
    habitats_m = []
    if frame_ll is not None and not frame_ll.is_empty:
        try:
            utm_epsg = _crs_epsg(frame_ll)
            to_m = _projector(frame_ll)
            to_ll = Transformer.from_crs(utm_epsg, 4326, always_xy=True)
            if parsed.get("boundary"):
                site_m = to_m(unary_union(parsed["boundary"]))
                if site_m.area <= 0:
                    out.append(unknown("coverage", "GEO-BOUNDARY-VALID", "boundary",
                                       "Site boundary has zero area after projection"))
                    site_m = None
            if parsed.get("survey_tracks"):
                recorded_m = unary_union([to_m(g) for g in parsed["survey_tracks"]])
            if parsed.get("planned_route"):
                planned_m = unary_union([to_m(g) for g in parsed["planned_route"]])
            if parsed.get("report_boundary") and site_m is not None:
                report_m = to_m(unary_union(parsed["report_boundary"]))
            if parsed.get("habitats"):
                habitats_m = [to_m(g) for g in parsed["habitats"]]
        except Exception as e:
            out.append(unknown("coverage", "GEO-BOUNDARY-VALID", "projection",
                               f"Geometries could not be projected to a metric CRS: {e}"))
            site_m = recorded_m = planned_m = report_m = None
            to_m = to_ll = None
            utm_epsg = None
            habitats_m = []

    if site_m is not None and report_m is not None and site_m.area > 0:
        diff = site_m.symmetric_difference(report_m).area / site_m.area
        if diff > 0.01:
            out.append(review("coverage", "GEO-BOUNDARY-VALID", "report_boundary",
                              "medium",
                              f"Report boundary differs from project boundary "
                              f"(symmetric difference {diff:.0%})", ["GEO-report_boundary"]))

    # Track integrity: segments too short to be a walk, declared gaps
    for i, g in enumerate(parsed.get("survey_tracks", [])):
        if g.geom_type == "LineString" and len(list(g.coords)) < 2:
            out.append(finding("coverage", "GEO-TRACK-GAP", f"survey_tracks[{i}]",
                               "medium", "Track segment has fewer than 2 points",
                               ["GEO-survey_tracks"]))
    raw_tracks = (geo.get("survey_tracks") or {}).get("features", [])
    for i, f in enumerate(raw_tracks):
        if (f.get("properties") or {}).get("gap"):
            out.append(finding("coverage", "GEO-TRACK-GAP", f"survey_tracks[{i}]",
                               "medium", "Track segment is declared incomplete",
                               ["GEO-survey_tracks"]))

    # Recorded track vs project boundary — independent of whether a planned
    # route exists.
    if site_m is not None and recorded_m is not None and recorded_m.length > 0:
        outside = recorded_m.difference(site_m).length
        if outside > tol:
            out.append(review("coverage", "GEO-ROUTE-DISCREPANCY", "survey_tracks",
                              "low", "Part of the recorded track lies outside the "
                              "site boundary", ["GEO-survey_tracks"]))

    # Planned vs recorded route: geometric difference in the shared metric CRS.
    # Portions of the planned route farther than the configured GPS tolerance
    # from every recorded track are unmatched segments — a potential recording
    # discrepancy for ecologist review, not proof of an ecological gap.
    if planned_m is not None and recorded_m is not None and to_m is not None:
        rec_buffer = recorded_m.buffer(tol)
        for i, g in enumerate(parsed["planned_route"]):
            gap = to_m(g).difference(rec_buffer)
            parts = [p for p in getattr(gap, "geoms", [gap])
                     if p.geom_type in ("LineString", "MultiLineString")]
            gap_len = sum(p.length for p in parts)
            if gap_len <= 1.0:
                continue
            unmatched = unary_union(parts) if parts else gap
            f = review("coverage", "GEO-ROUTE-DISCREPANCY", f"planned_route[{i}]",
                       "medium",
                       f"Planned route segment {i} has {gap_len:.0f} m with no "
                       f"recorded track within {tol:.0f} m — a potential "
                       "recording discrepancy for ecologist assessment",
                       ["GEO-planned_route", "GEO-survey_tracks"])
            # `unmatched` is in the metric UTM CRS used for distance checks.
            # Store a WGS84 copy for map display; the finding keeps its CRS tag
            # so consumers never mistake projected metres for lon/lat.
            try:
                from shapely.geometry import mapping
                if to_ll is not None and utm_epsg is not None:
                    f["unmatched_geometry"] = mapping(
                        transform(to_ll.transform, unmatched))
                    f["unmatched_geometry_crs"] = "EPSG:4326"
                else:
                    f["unmatched_geometry"] = mapping(unmatched)
                    f["unmatched_geometry_crs"] = f"EPSG:{utm_epsg}"
            except Exception:
                pass
            out.append(f)

    # Habitats without nearby recorded track -> potential coverage gap for review
    if habitats_m and recorded_m is not None:
        for i, poly in enumerate(habitats_m):
            if poly.distance(recorded_m) > tol:
                out.append(review("coverage", "GEO-HABITAT-COVERAGE", f"habitats[{i}]",
                                  "medium",
                                  "Mapped habitat polygon has no recorded track within "
                                  f"{tol:.0f} m; possible coverage gap for ecologist "
                                  "assessment (walkovers are responsive, not quantitative)",
                                  ["GEO-habitats", "GEO-survey_tracks"]))

    # Observation coordinates: validity handled in integrity; here, boundary & precision
    if site_m is not None and to_m is not None:
        for o in obs:
            lat, lon, unc = number(o.get("lat")), number(o.get("lon")), number(o.get("uncertainty_m"))
            if lat is None or lon is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                continue  # INT-COORD reports unusable coordinates
            pt = to_m(Point(lon, lat))
            if not site_m.covers(pt):
                out.append(finding("coverage", "GEO-OUTSIDE-BOUNDARY", o["id"], "medium",
                                   f"{o['id']} lies outside the site boundary", [o["id"]]))
            if unc is None:
                out.append(review("coverage", "GEO-COORDS", o["id"], "low",
                                  f"{o['id']} location precision is not stated",
                                  [o["id"]]))
    return out


# ------------------------------------------------------------------ timing --

def timing(run: str) -> list[dict]:
    meta = store.get(run, "meta", "project") or {}
    out, events = [], records(run, "survey")
    try:
        lat, lon = float(meta["lat"]), float(meta["lon"])
    except (KeyError, TypeError, ValueError):
        return [unknown("timing", "NBW-ARRIVAL-SUNSET", "site",
                        "Project latitude/longitude missing; sunset cannot be computed")]
    proj_tzname = (meta.get("timezone") or "").strip() or config.TIMEZONE
    try:
        ZoneInfo(proj_tzname)
    except ZoneInfoNotFoundError:
        return [unknown("timing", "NBW-CHRONOLOGY", "site",
                        f"Project timezone {proj_tzname!r} is not a valid IANA zone")]
    as_of = _safe_date(meta.get("as_of") or config.ASSESSMENT_DATE
                       or date.today().isoformat())
    min_after = params("NBW-WALK-START").get("min_after_sunset_min", 30)
    review_at = params("NBW-WALK-START").get("review_indicator_min", 60)

    parsed_days = []
    for e in events:
        eid = e["id"]
        ev = [eid]

        def add(rule, sev, msg, status="failed"):
            out.append(finding("timing", rule, eid, sev, f"{eid}: {msg}", ev, status=status))

        try:
            day = _date(e.get("survey_date"))
            tzname = (e.get("timezone") or "").strip() or proj_tzname
            ZoneInfo(tzname)  # validate early
        except (ValueError, ZoneInfoNotFoundError):
            out.append(unknown("timing", "NBW-WALK-START", eid,
                               f"{eid}: survey_date or timezone is unreadable", ev))
            continue
        if tzname != proj_tzname:
            out.append(review("timing", "NBW-CHRONOLOGY", eid, "medium",
                              f"{eid}: survey timezone {tzname} differs from the "
                              f"project timezone {proj_tzname}; times are assessed "
                              "in the survey's own timezone", ev))
        parsed_days.append((day, _season(day), eid))
        sun = sunset(day, lat, lon)

        def T(field):
            v = (e.get(field) or "").strip()
            return local_dt(day, v, tzname) if v else None

        try:
            arrival, stat_start = T("arrival_time"), T("stationary_observation_start")
            stat_end, walk_start, walk_end = (T("stationary_observation_end"),
                                              T("walk_start"), T("walk_end"))
        except ValueError:
            out.append(unknown("timing", "NBW-CHRONOLOGY", eid,
                               f"{eid}: a timestamp is unreadable", ev))
            continue

        # Arrival before sunset (BCT 8.2.16)
        if arrival is None:
            out.append(nodoc("timing", "NBW-ARRIVAL-SUNSET", eid, "high",
                             f"{eid}: arrival time not recorded — cannot confirm the "
                             "surveyor was on site before sunset", ev))
        elif arrival >= sun:
            add("NBW-ARRIVAL-SUNSET", "high",
                f"arrived {arrival.strftime('%H:%M')} at or after sunset "
                f"{sun.strftime('%H:%M')}")

        # Stationary observation period documented
        if stat_start is None:
            out.append(nodoc("timing", "NBW-STATIONARY-OBS", eid, "medium",
                             f"{eid}: stationary observation period not documented", ev))
        elif stat_end is not None and stat_end <= stat_start:
            add("NBW-STATIONARY-OBS", "medium",
                "stationary observation end is not after its start")
        elif stat_end is None:
            out.append(review("timing", "NBW-STATIONARY-OBS", eid, "low",
                              f"{eid}: stationary observation end time not recorded", ev))

        # Walking must not start before 30 min after sunset; >60 min is a review
        # indicator, not an automatic failure (timings may be adjusted if justified)
        if walk_start is None:
            out.append(nodoc("timing", "NBW-WALK-START", eid, "high",
                             f"{eid}: walk start time not recorded — the sunset "
                             "condition cannot be assessed", ev))
        else:
            delta = (walk_start - sun).total_seconds() / 60
            justified = bool((e.get("deviation_notes") or "").strip())
            if delta < min_after:
                msg = (f"walking began {delta:.0f} min after sunset, before the "
                       f"{min_after}-minute guidance minimum")
                if justified:
                    out.append(review("timing", "NBW-WALK-START", eid, "high",
                                      msg + "; a justification is documented — ecologist "
                                      "to assess", ev))
                else:
                    add("NBW-WALK-START", "high", msg)
            elif delta > review_at:
                msg = (f"walking began {delta:.0f} min after sunset; guidance context "
                       f"is up to ~{review_at} min depending on live observations")
                if justified:
                    msg += "; justification documented"
                out.append(review("timing", "NBW-WALK-START", eid, "medium", msg, ev))

        if walk_end is None:
            out.append(nodoc("timing", "NBW-WALK-END", eid, "medium",
                             f"{eid}: walk end time not recorded", ev))
        elif walk_start is not None and walk_end <= walk_start:
            add("NBW-WALK-END", "medium", "walk end is not after walk start")

        # Chronology across the activity periods. Only supplied fields are
        # ordered; each missing field already has its own finding above.
        seq = [("arrival", arrival), ("stationary observation start", stat_start),
               ("stationary observation end", stat_end),
               ("walk start", walk_start), ("walk end", walk_end)]
        present = [(n, t) for n, t in seq if t is not None]
        if any(b[1] < a[1] for a, b in zip(present, present[1:])):
            add("NBW-CHRONOLOGY", "medium",
                "recorded activity times are out of order "
                f"({', '.join(n for n, _ in present)})")

        # Material timing deviations need a documented explanation
        if any(f["rule"] in TIMING_RULES and f["status"] in ("failed", "review_required")
               and f["subject"] == eid for f in out) \
                and not (e.get("deviation_notes") or "").strip():
            out.append(review("timing", "NBW-DEVIATION-JUSTIFIED", eid, "medium",
                              f"{eid}: timing deviation has no documented justification",
                              ev))

        # Weather: documented at start and end; suboptimal conditions are a
        # review indicator, never an automatic pass/fail. Qualitative records
        # (Beaufort wind, condition descriptions) count as documentation, but
        # numeric thresholds are only assessed on genuine numeric measurements
        # — qualitative values are reported as unassessable, never converted.
        w = params("NBW-WEATHER-CONDITIONS")
        endpoints = {}
        for phase in ("start", "end"):
            p = f"weather_{phase}_"
            temp = number(e.get(p + "temp_c"))
            wind = number(e.get(p + "wind_ms"))
            rain = number(e.get(p + "rain_mm"))
            desc = {k: (e.get(p + k) or "").strip() for k in
                    ("temp_desc", "wind_beaufort", "wind_desc", "rain_desc",
                     "conditions_desc")}
            aspects = {
                "temperature": temp is not None or bool(desc["temp_desc"]),
                "wind": wind is not None or bool(desc["wind_beaufort"]
                                              or desc["wind_desc"]),
                "rainfall/conditions": rain is not None
                    or bool(desc["rain_desc"] or desc["conditions_desc"]),
            }
            endpoints[phase] = {"temp": temp, "wind": wind, "rain": rain,
                                "desc": desc, "aspects": aspects,
                                "documented": any(aspects.values()),
                                "complete": all(aspects.values())}
        wx_notes = (e.get("weather_notes") or "").strip()
        if not endpoints["start"]["documented"] \
                and not endpoints["end"]["documented"]:
            if wx_notes:
                out.append(review("timing", "NBW-WEATHER-RECORDED", eid, "medium",
                                  f"{eid}: weather is documented only in survey "
                                  "notes; start/end measurements are not recorded "
                                  "separately", ev))
            else:
                out.append(nodoc("timing", "NBW-WEATHER-RECORDED", eid, "medium",
                                 f"{eid}: no weather conditions recorded", ev))
        else:
            gaps = []
            for phase in ("start", "end"):
                ep = endpoints[phase]
                if not ep["documented"]:
                    gaps.append(phase)
                elif not ep["complete"]:
                    missing = [a for a, ok in ep["aspects"].items() if not ok]
                    gaps.append(f"{phase} (missing {', '.join(missing)})")
            if gaps:
                out.append(review(
                    "timing", "NBW-WEATHER-RECORDED", eid, "medium",
                    f"{eid}: weather is not fully recorded at both the start "
                    f"and end of the survey ({'; '.join(gaps)})", ev))
            else:
                breaches, unassessed = [], []
                for phase in ("start", "end"):
                    ep = endpoints[phase]
                    label = phase
                    if ep["temp"] is not None:
                        if ep["temp"] < w.get("review_temp_c", 10):
                            breaches.append(f"{label} temp {ep['temp']:g} C")
                    elif ep["desc"]["temp_desc"]:
                        unassessed.append(
                            f"{label} temperature ({ep['desc']['temp_desc']})")
                    wind_desc = ep["desc"]["wind_beaufort"] \
                        or ep["desc"]["wind_desc"]
                    if ep["wind"] is not None:
                        if ep["wind"] > w.get("review_wind_ms", 5):
                            breaches.append(f"{label} wind {ep['wind']:g} m/s")
                    elif wind_desc:
                        unassessed.append(
                            f"{label} wind ({wind_desc}, qualitative — "
                            "m/s threshold not assessed)")
                    rain_qual = ep["desc"]["rain_desc"] \
                        or ep["desc"]["conditions_desc"]
                    if ep["rain"] is not None:
                        if ep["rain"] > w.get("review_rain_mm", 0.5):
                            breaches.append(f"{label} rain {ep['rain']:g} mm/h")
                    elif rain_qual:
                        unassessed.append(
                            f"{label} rainfall/conditions ({rain_qual}, "
                            "qualitative — mm threshold not assessed)")
                if breaches or unassessed:
                    parts = []
                    if breaches:
                        parts.append("Conditions may reduce bat activity ("
                                     + "; ".join(breaches) + ")")
                    if unassessed:
                        parts.append("measurements that could not be assessed "
                                     "against numeric thresholds: "
                                     + "; ".join(unassessed))
                    msg = ("; ".join(parts)
                           + ". Ecologist to assess whether the survey "
                           "remains valid")
                    if wx_notes:
                        msg += f". Notes: {wx_notes}"
                    out.append(review("timing", "NBW-WEATHER-CONDITIONS", eid,
                                      "medium", msg, ev))

    # Survey effort: seasons, spacing, declared project requirements.
    # There is no universal visit count — effort is judged against site
    # suitability and project requirements by the ecologist.
    if parsed_days:
        required = meta.get("required_seasons") or []
        have = {s for _, s, _ in parsed_days}
        for season in required:
            if season not in have:
                out.append(review("timing", "NBW-EFFORT-SEASON", "site", "high",
                                  f"No {season} survey on record; the project "
                                  "requirements include this season", []))
        gap_days = params("NBW-EFFORT-SPACING").get("min_gap_days", 21)
        for season in sorted({s for _, s, _ in parsed_days}):
            days = sorted(d for d, s, _ in parsed_days if s == season)
            for a, b in zip(days, days[1:]):
                if (b - a).days < gap_days:
                    out.append(review("timing", "NBW-EFFORT-SPACING", f"{a}/{b}",
                                      "medium",
                                      f"Visits on {a} and {b} are { (b - a).days } days "
                                      f"apart; guidance recommends at least {gap_days} "
                                      "days (successive-night walkovers may form one "
                                      "visit — ecologist to confirm)", []))

    # Survey age: FieldProof internal review indicator only — NOT an official
    # threshold. BCT 2.6.16-2.6.21 leaves currency to ecologist judgement.
    age_limit = params("NBW-SURVEY-AGE").get("internal_review_after_months", 24)
    for day, _season_name, eid in parsed_days:
        if as_of and _months_between(day, as_of) > age_limit:
            out.append(review("timing", "NBW-SURVEY-AGE", eid, "medium",
                              f"{eid}: survey is over {age_limit} months old "
                              "(FieldProof internal review indicator, not an "
                              "official limit); currency depends on method, "
                              "limitations and site change — ecologist to assess "
                              "(BCT 2.6.16-2.6.21)", [eid]))
    return out


def _safe_date(value):
    try:
        return _date(value)
    except (ValueError, TypeError):
        return None


# -------------------------------------------------------------- methodology --

REPORT_DOCS = {
    "NBW-DOC-SURVEY-DESIGN": (["objective", "predetermined route", "survey design",
                               "walkover route", "route design"], "medium"),
    "NBW-DOC-BACKGROUND": (["desk", "background", "data search", "phase 1",
                            "precedent", "historic"], "low"),
    "NBW-DOC-SURVEYOR": (["competence", "experience", "licence", "qualified",
                          "ecologist", "surveyor"], "low"),
    "NBW-DOC-ACOUSTIC": (["acoustic", "recording", "call", "audio", "analysed",
                          "analyzed", "detector"], "low"),
    "NBW-DOC-NARRATIVE": (["time-stamped", "timestamped", "timed observation",
                           "observation log", "narrative", "time of observation"], "low"),
    "NBW-DOC-SPECIES-ID": (["species", "genus", "identified to", "taxon"], "low"),
    "NBW-DOC-LIMITATIONS": (["limitation", "deviation", "constraint",
                             "restricted access", "caveat", "assumption"], "medium"),
}


def methodology(run: str) -> list[dict]:
    out, events = [], records(run, "survey")
    pages = records(run, "page")
    text = "\n".join(p["text"] for p in pages).lower()
    readable = any(p.get("text", "").strip() for p in pages)
    if pages and not readable:
        out.append(unknown("methodology", "NBW-DOC-LIMITATIONS", "report",
                           "Report contains no extractable text; documentation "
                           "checks cannot run", [f"DOC-p{p['page']}" for p in pages[:1]]))
        return out

    for e in events:
        eid = e["id"]

        def miss(rule, sev, what):
            out.append(finding("methodology", rule, f"{eid}", sev,
                               f"{eid}: {what} is not documented", [eid]))

        def rev(rule, sev, what):
            out.append(review("methodology", rule, eid, sev,
                              f"{eid}: {what} is not documented — ecologist to "
                              "confirm whether it applies", [eid]))

        if not (e.get("method") or "").strip():
            miss("NBW-DOC-METHOD", "high", "survey method")
        if not (e.get("equipment") or "").strip():
            miss("NBW-DOC-EQUIPMENT", "high", "detector/recording equipment")
        if not (e.get("surveyor") or "").strip():
            miss("NBW-DOC-SURVEYOR", "medium", "surveyor identity")
        elif not (e.get("competence_notes") or "").strip():
            rev("NBW-DOC-SURVEYOR", "low", "surveyor competence information")
        if not (e.get("route_notes") or "").strip() and "planned_route" not in \
                (store.get(run, "meta", "geo") or {}):
            rev("NBW-DOC-ROUTE", "low", "route walked / GPS track")
        if not (e.get("acoustic_notes") or "").strip():
            rev("NBW-DOC-ACOUSTIC", "low",
                "acoustic recordings and their analysis (if any)")

    # Report-level documentation, checked against the report text only
    for rule_id, (phrases, sev) in REPORT_DOCS.items():
        if text and not any(p in text for p in phrases):
            out.append(review("methodology", rule_id, "report", sev,
                              "The report does not appear to document: "
                              + rule_id.replace("NBW-DOC-", "").lower().replace("-", " ")
                              + " — ecologist to confirm", []))
    # Weather documentation: CSV fields (numeric or qualitative) and survey
    # notes all count as recorded weather evidence.
    weather_keys = [f"weather_{p}_{m}" for p in ("start", "end")
                    for m in ("temp_c", "temp_desc", "wind_ms", "wind_beaufort",
                              "wind_desc", "rain_mm", "rain_desc",
                              "conditions_desc")]
    weather_recorded = any((e.get(k) or "").strip() for e in events
                           for k in weather_keys) \
        or any((e.get("weather_notes") or "").strip() for e in events) \
        or any(p in text for p in ("weather", "temperature", "wind", "rain"))
    if events and not weather_recorded:
        out.append(review("methodology", "NBW-WEATHER-RECORDED", "report", "medium",
                          "Weather conditions are not documented in the survey "
                          "records or the report", [e["id"] for e in events]))
    return out


# ---------------------------------------------------------------- integrity --

def _known_taxon(name: str) -> bool:
    n = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not n:
        return False
    if n in UK_BAT_SPECIES:
        return True
    parts = n.split()
    # genus + informal species rank, e.g. "Myotis sp.", "Pipistrellus spp."
    if len(parts) == 2 and parts[0] in UK_BAT_GENERA and \
            parts[1] in ("sp.", "spp.", "sp", "spec.", "species"):
        return True
    # a known genus alone
    if len(parts) == 1 and parts[0] in UK_BAT_GENERA:
        return True
    # recognised English common names ending in "bat"
    return bool(re.fullmatch(r"[a-z]+ ?bat", n)) and parts[0] in {
        "common", "soprano", "natters", "brandts", "daubenton", "nathusius",
        "noctule", "leislers", "serotine", "horseshoe"}


def _photo_matches(cited: str, photos: set) -> bool:
    """A photo citation resolves only against the full project-relative path.

    A bare filename is accepted only when it identifies exactly one submitted
    photo; identical filenames in different folders stay distinct.
    """
    cited = (cited or "").strip().replace("\\", "/")
    if not cited:
        return False
    parts = [p for p in cited.split("/") if p not in ("", ".")]
    if not parts or ".." in parts or cited.startswith("/"):
        return False
    norm = "/".join(parts)
    if norm in photos:
        return True
    candidates = {p for p in photos
                  if p == norm or p.endswith("/" + norm)
                  or ("/" not in norm and p.rsplit("/", 1)[-1] == norm)}
    return len(candidates) == 1


def integrity(run: str) -> list[dict]:
    out, meta = [], store.get(run, "meta", "project") or {}
    obs, surveys = records(run, "observation"), records(run, "survey")
    photos = set(meta.get("photos") or [])
    proj_tzname = (meta.get("timezone") or "").strip() or config.TIMEZONE
    as_of = _safe_date(meta.get("as_of") or config.ASSESSMENT_DATE
                       or date.today().isoformat())

    def add(rule, subject, sev, msg, ev=(), status="failed"):
        out.append(finding("integrity", rule, subject, sev, msg, ev, status=status))

    # Survey IDs: detect empty, generated and duplicated source IDs. The first
    # record keeps the lookup slot; duplicates are still flagged, not hidden.
    by_source, survey_src_seen = {}, {}
    for s in surveys:
        sid = s["id"]
        src = (s.get("source_id") or "").strip()
        flagged = s.get("generated_id") or s.get("duplicate_id") or not src
        if flagged:
            add("INT-ID", sid, "medium",
                f"{sid}: survey source record ID is empty or reused "
                f"(original: {s.get('source_id')!r})", [sid])
        if src and not flagged:
            if src in survey_src_seen:
                add("INT-ID", sid, "medium",
                    f"{sid}: duplicate survey source ID {src!r} (also used by "
                    f"{survey_src_seen[src]})", [sid, survey_src_seen[src]])
            else:
                survey_src_seen[src] = sid
        by_source.setdefault(src or sid, s)
        by_source.setdefault(sid, s)

    known_ids = {(o.get("source_id") or "").strip() or o["id"] for o in obs} | set(by_source)

    seen = {}
    for o in obs:
        oid = o["id"]
        ev = [oid]

        if o.get("generated_id") or o.get("duplicate_id") or \
                not (o.get("source_id") or "").strip():
            add("INT-ID", oid, "medium",
                f"{oid}: source record ID is empty or reused "
                f"(original: {o.get('source_id')!r})", ev)
        species = (o.get("species") or "").strip()
        o_dt, o_lat, o_lon = o.get("datetime") or "", o.get("lat"), o.get("lon")
        key = (species.lower(), o_dt, o_lat, o_lon)
        if key in seen:
            add("INT-DUP", oid, "low", f"{oid} duplicates {seen[key]}",
                [oid, seen[key]])
        seen.setdefault(key, oid)

        event = by_source.get((o.get("survey_id") or "").strip()) or \
            by_source.get(o.get("survey_id") or "")
        if not event:
            add("INT-REF", oid, "high",
                f"{oid} points to unknown survey {o.get('survey_id')!r}", ev)
        else:
            try:
                when = obs_dt(o_dt)
                day = _date(event.get("survey_date"))
                tzname = (event.get("timezone") or "").strip() or proj_tzname
                event_tz = ZoneInfo(tzname)
                # Compare calendar dates in the survey's own timezone so an
                # explicit UTC offset cannot shift the observation to another day.
                if when.astimezone(event_tz).date() != day:
                    add("INT-DATE", oid, "high",
                        f"{oid} is dated {when.astimezone(event_tz).date()} but "
                        f"survey {event['id']} was on {day}", [oid, event["id"]])
                ws, we = (event.get("walk_start") or "").strip(), \
                         (event.get("walk_end") or "").strip()
                if ws and we:
                    start, end = local_dt(day, ws, tzname), local_dt(day, we, tzname)
                    if end <= start:
                        add("INT-DATE", event["id"], "high",
                            f"{event['id']}: walk end is not after walk start",
                            [event["id"]])
                    elif not start <= when <= end:
                        add("INT-DATE", oid, "high",
                            f"{oid} was logged outside the walking window of "
                            f"{event['id']}", [oid, event["id"]])
                else:
                    add("INT-DATE", oid, "medium",
                        f"{oid}: survey {event['id']} has no walk window to check "
                        "the observation against", [oid, event["id"]])
            except (ValueError, ZoneInfoNotFoundError):
                add("INT-DATE", oid, "medium",
                    f"{oid}: date or time cannot be verified", ev)

        if o.get("photo") and not _photo_matches(o["photo"], photos):
            add("INT-PHOTO", oid, "medium",
                f"{oid} cites missing photo {o['photo']!r}", ev)
        lat, lon = number(o.get("lat")), number(o.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90) \
                or not (-180 <= lon <= 180):
            add("INT-COORD", oid, "medium",
                f"{oid} has missing or unusable coordinates", ev)
        if not _known_taxon(species):
            out.append(review("integrity", "INT-TAXON", oid, "low",
                              f"{oid}: taxon {species!r} is unrecognised or "
                              "ambiguous — ecologist to verify the identification",
                              ev))

    for s in surveys:
        sid = s["id"]
        day = _safe_date(s.get("survey_date"))
        if day and as_of and day > as_of:
            add("INT-CONSIST", sid, "medium",
                f"{sid}: survey date {day} is after the assessment date "
                f"{as_of}", [sid])
        stz = (s.get("timezone") or "").strip() or proj_tzname
        if stz != proj_tzname:
            add("INT-CONSIST", sid, "medium",
                f"{sid}: survey timezone {stz} differs from project timezone "
                f"{proj_tzname}", [sid])
        ws, we = (s.get("walk_start") or "").strip(), (s.get("walk_end") or "").strip()
        if day and ws and we:
            try:
                if local_dt(day, we, stz) <= local_dt(day, ws, stz):
                    add("INT-DATE", sid, "high",
                        f"{sid}: walk end is not after walk start", [sid])
            except (ValueError, ZoneInfoNotFoundError):
                pass

    survey_keys = set(by_source)
    for w in records(run, "weather"):
        key = (w.get("survey_id") or "").strip()
        if not key:
            add("INT-REF", w["id"], "medium",
                f"{w['id']}: weather record has no survey_id", [w["id"]])
        elif key not in survey_keys and key.replace(" ", "") not in survey_keys:
            add("INT-REF", w["id"], "high",
                f"{w['id']} points to unknown survey {key!r}", [w["id"]])

    for page in records(run, "page"):
        for ref in sorted(set(re.findall(r"\b(?:OBS|SV)-\d+\b", page["text"]))
                          - known_ids):
            add("INT-REF", ref, "critical",
                f"Report {page.get('locator', 'page')} cites {ref}, which does not "
                "exist in the submitted records",
                [f"DOC-p{page['page']}"])
    return out


CHECKS = {"coverage": coverage, "timing": timing,
          "methodology": methodology, "integrity": integrity}
