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


def params(rule_id: str) -> dict:
    return get_rule(rule_id).get("params") or {}


def finding(node, rule, subject, severity, message, evidence=(), status="failed") -> dict:
    fid = "F-" + hashlib.sha1(f"{node}|{rule}|{subject}".encode()).hexdigest()[:8]
    return {"id": fid, "node": node, "rule": rule, "subject": subject, "severity": severity,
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


def _projector(geom):
    """Transformer from WGS84 to a local metric CRS centred on the geometry."""
    c = geom.centroid
    epsg = (32600 if c.y >= 0 else 32700) + int((c.x + 180) // 6) + 1
    t = Transformer.from_crs(4326, epsg, always_xy=True)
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
    return utc.astimezone(LONDON)


def _date(value):
    return date.fromisoformat(str(value).strip()[:10])


def _hm(value):
    """Parse 'HH:MM' or 'HH:MM:SS' into a time."""
    parts = [int(x) for x in str(value).strip().split(":")]
    if len(parts) < 2:
        raise ValueError("not a time")
    return time(parts[0], parts[1], parts[2] if len(parts) > 2 else 0)


def local_dt(day: date, hhmm: str, tzname: str) -> datetime:
    try:
        tz = ZoneInfo(tzname or config.TIMEZONE)
    except ZoneInfoNotFoundError:
        raise ValueError(f"unknown timezone {tzname!r}")
    return datetime.combine(day, _hm(hhmm), tzinfo=tz)


def obs_dt(value: str) -> datetime:
    """Parse an observation timestamp; naive values are Europe/London local."""
    dt = datetime.fromisoformat(str(value).strip())
    return dt if dt.tzinfo else dt.replace(tzinfo=LONDON)


def _season(day: date) -> str:
    return SEASONS.get(day.month, "winter")


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)


# ---------------------------------------------------------------- coverage --

def _valid_geoms(data, rule_id, name, node, out) -> list:
    """Shape every feature; flag invalid/empty geometry. Returns shapely geoms."""
    geoms = []
    feats = data.get("features") if isinstance(data, dict) else None
    if data.get("type") != "FeatureCollection" or not isinstance(feats, list) or not feats:
        out.append(finding(node, rule_id, name, "high",
                           f"{name}: not a usable FeatureCollection", [f"GEO-{name}"]))
        return geoms
    for i, f in enumerate(feats):
        try:
            g = shape(f.get("geometry") or {})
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

    site_m = recorded_m = planned_m = None
    if parsed.get("boundary"):
        site_ll = unary_union(parsed["boundary"])
        to_m = _projector(site_ll)
        site_m = to_m(site_ll)
        if site_m.area <= 0:
            out.append(unknown("coverage", "GEO-BOUNDARY-VALID", "boundary",
                               "Site boundary has zero area after projection"))
            site_m = None
    if parsed.get("survey_tracks"):
        # tracks need their own metric frame if no boundary exists
        frame = unary_union(parsed["survey_tracks"])
        to_m_t = _projector(frame)
        recorded_m = unary_union([to_m_t(g) for g in parsed["survey_tracks"]])
    if parsed.get("planned_route"):
        frame = unary_union(parsed["planned_route"])
        to_m_p = _projector(frame)
        planned_m = unary_union([to_m_p(g) for g in parsed["planned_route"]])

    if site_m is not None and parsed.get("report_boundary"):
        # reproject report boundary with the site frame
        site_ll = unary_union(parsed["boundary"])
        to_m = _projector(site_ll)
        other = to_m(unary_union(parsed["report_boundary"]))
        if site_m.area > 0:
            diff = site_m.symmetric_difference(other).area / site_m.area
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

    # Planned vs recorded route comparison (metric CRS, review indicators only)
    if planned_m is not None and recorded_m is not None:
        rec_len, plan_len = recorded_m.length, planned_m.length
        floor = params("GEO-ROUTE-DISCREPANCY").get("length_ratio_floor", 0.8)
        if plan_len > 0 and rec_len / plan_len < floor:
            out.append(review("coverage", "GEO-ROUTE-DISCREPANCY", "survey_tracks",
                              "medium",
                              f"Recorded track is {rec_len / plan_len:.0%} of the planned "
                              f"route length; possible missing segments",
                              ["GEO-survey_tracks", "GEO-planned_route"]))
        # Each planned feature should pass near some recorded track
        plan_feats = parsed["planned_route"]
        rec_feats = parsed["survey_tracks"]
        if plan_feats and rec_feats:
            # put both in one metric frame centred on the planned route
            frame = unary_union(plan_feats + rec_feats)
            to_m = _projector(frame)
            rec_net = unary_union([to_m(g) for g in rec_feats])
            for i, g in enumerate(plan_feats):
                verts = [to_m(Point(c[0], c[1])) for c in
                         (list(g.coords) if g.geom_type == "LineString" else [])]
                if verts and min(v.distance(rec_net) for v in verts) > tol:
                    out.append(review("coverage", "GEO-ROUTE-DISCREPANCY",
                                      f"planned_route[{i}]", "medium",
                                      f"Planned route segment {i} has no recorded track "
                                      f"within {tol:.0f} m",
                                      ["GEO-planned_route", "GEO-survey_tracks"]))
        if site_m is not None and recorded_m.length > 0:
            site_frame = unary_union(parsed["boundary"])
            to_m_s = _projector(site_frame)
            rec_in_site = unary_union([to_m_s(g) for g in rec_feats])
            outside = rec_in_site.difference(site_m).length
            if outside > tol:
                out.append(review("coverage", "GEO-ROUTE-DISCREPANCY", "survey_tracks",
                                  "low", "Part of the recorded track lies outside the "
                                  "site boundary", ["GEO-survey_tracks"]))

    # Habitats without nearby recorded track -> potential coverage gap for review
    if parsed.get("habitats") and parsed.get("survey_tracks"):
        frame = unary_union(parsed["habitats"] + parsed["survey_tracks"])
        to_m = _projector(frame)
        rec_net = unary_union([to_m(g) for g in parsed["survey_tracks"]])
        for i, g in enumerate(parsed["habitats"]):
            poly = to_m(g)
            if poly.distance(rec_net) > tol:
                out.append(review("coverage", "GEO-HABITAT-COVERAGE", f"habitats[{i}]",
                                  "medium",
                                  "Mapped habitat polygon has no recorded track within "
                                  f"{tol:.0f} m; possible coverage gap for ecologist "
                                  "assessment (walkovers are responsive, not quantitative)",
                                  ["GEO-habitats", "GEO-survey_tracks"]))

    # Observation coordinates: validity handled in integrity; here, boundary & precision
    if site_m is not None:
        site_frame = unary_union(parsed["boundary"])
        to_m_s = _projector(site_frame)
        for o in obs:
            lat, lon, unc = number(o.get("lat")), number(o.get("lon")), number(o.get("uncertainty_m"))
            if lat is None or lon is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                continue  # INT-COORD reports unusable coordinates
            pt = to_m_s(Point(lon, lat))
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
            tzname = (e.get("timezone") or "").strip() or config.TIMEZONE
            ZoneInfo(tzname)  # validate early
        except (ValueError, ZoneInfoNotFoundError):
            out.append(unknown("timing", "NBW-WALK-START", eid,
                               f"{eid}: survey_date or timezone is unreadable", ev))
            continue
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
        elif arrival > sun:
            add("NBW-ARRIVAL-SUNSET", "high",
                f"arrived {arrival.strftime('%H:%M')} after sunset "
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

        # Chronology across the activity periods
        seq = [("arrival", arrival), ("stationary observation", stat_start),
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

        # Weather: recorded at start and end; suboptimal conditions are a
        # review indicator, never an automatic pass/fail
        w = params("NBW-WEATHER-CONDITIONS")
        start_vals = [number(e.get(k)) for k in
                      ("weather_start_temp_c", "weather_start_wind_ms", "weather_start_rain_mm")]
        end_vals = [number(e.get(k)) for k in
                    ("weather_end_temp_c", "weather_end_wind_ms", "weather_end_rain_mm")]
        if all(v is None for v in start_vals + end_vals):
            out.append(nodoc("timing", "NBW-WEATHER-RECORDED", eid, "medium",
                             f"{eid}: no weather conditions recorded", ev))
        else:
            if any(v is None for v in start_vals) or any(v is None for v in end_vals):
                out.append(review("timing", "NBW-WEATHER-RECORDED", eid, "medium",
                                  f"{eid}: weather is not recorded at both the start "
                                  "and end of the survey", ev))
            breaches = []
            for label, vals in (("start", start_vals), ("end", end_vals)):
                temp, wind, rain = vals
                if temp is not None and temp < w.get("review_temp_c", 10):
                    breaches.append(f"{label} temp {temp:g} C")
                if wind is not None and wind > w.get("review_wind_ms", 5):
                    breaches.append(f"{label} wind {wind:g} m/s")
                if rain is not None and rain > w.get("review_rain_mm", 0.5):
                    breaches.append(f"{label} rain {rain:g} mm/h")
            if breaches:
                msg = ("Conditions may reduce bat activity ("
                       + "; ".join(breaches) + "); ecologist to assess whether the "
                       "survey remains valid")
                if (e.get("weather_notes") or "").strip():
                    msg += f". Notes: {e['weather_notes'].strip()}"
                out.append(review("timing", "NBW-WEATHER-CONDITIONS", eid, "medium", msg, ev))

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

    # Survey age: review indicator only, never an automatic expiry
    age_limit = params("NBW-SURVEY-AGE").get("review_after_months", 24)
    for day, _season_name, eid in parsed_days:
        if as_of and _months_between(day, as_of) > age_limit:
            out.append(review("timing", "NBW-SURVEY-AGE", eid, "medium",
                              f"{eid}: survey is over {age_limit} months old; currency "
                              "depends on method, limitations and site change — "
                              "ecologist to assess (BCT 2.6.16-2.6.21)", [eid]))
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
    # Weather documentation: CSV fields count too
    weather_recorded = any(number(e.get(k)) is not None for e in events
                           for k in ("weather_start_temp_c", "weather_end_temp_c")) \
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


def integrity(run: str) -> list[dict]:
    out, meta = [], store.get(run, "meta", "project") or {}
    obs, surveys = records(run, "observation"), records(run, "survey")
    by_source = {s.get("source_id") or s["id"]: s for s in surveys}
    known_ids = {o.get("source_id") or o["id"] for o in obs} | set(by_source)
    photo_names = {p.rsplit("/", 1)[-1] for p in meta.get("photos", [])}
    as_of = _safe_date(meta.get("as_of") or config.ASSESSMENT_DATE
                       or date.today().isoformat())

    def add(rule, subject, sev, msg, ev=(), status="failed"):
        out.append(finding("integrity", rule, subject, sev, msg, ev, status=status))

    seen = {}
    for o in obs:
        oid = o["id"]
        ev = [oid]

        if o.get("duplicate_id") or not (o.get("source_id") or "").strip():
            add("INT-ID", oid, "medium",
                f"{oid}: source record ID is empty or reused "
                f"(original: {o.get('source_id')!r})", ev)
        key = (o["species"].lower(), o["datetime"], o["lat"], o["lon"])
        if key in seen:
            add("INT-DUP", oid, "low", f"{oid} duplicates {seen[key]}",
                [oid, seen[key]])
        seen.setdefault(key, oid)

        event = by_source.get(o.get("survey_id", ""))
        if not event:
            add("INT-REF", oid, "high",
                f"{oid} points to unknown survey {o.get('survey_id')!r}", ev)
        else:
            try:
                when = obs_dt(o["datetime"])
                day = _date(event.get("survey_date"))
                tzname = (event.get("timezone") or "").strip() or config.TIMEZONE
                if when.date().isoformat() != day.isoformat():
                    add("INT-DATE", oid, "high",
                        f"{oid} is dated {when.date()} but survey "
                        f"{event['id']} was on {day}", [oid, event["id"]])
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

        if o.get("photo"):
            name = o["photo"].rsplit("/", 1)[-1]
            if name not in photo_names:
                add("INT-PHOTO", oid, "medium",
                    f"{oid} cites missing photo {o['photo']!r}", ev)
        lat, lon = number(o.get("lat")), number(o.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90) \
                or not (-180 <= lon <= 180):
            add("INT-COORD", oid, "medium",
                f"{oid} has missing or unusable coordinates", ev)
        if not _known_taxon(o.get("species", "")):
            out.append(review("integrity", "INT-TAXON", oid, "low",
                              f"{oid}: taxon {o.get('species')!r} is unrecognised or "
                              "ambiguous — ecologist to verify the identification",
                              ev))

    for s in surveys:
        day = _safe_date(s.get("survey_date"))
        if day and as_of and day > as_of:
            add("INT-CONSIST", s["id"], "medium",
                f"{s['id']}: survey date {day} is after the assessment date "
                f"{as_of}", [s["id"]])
        ws, we = (s.get("walk_start") or "").strip(), (s.get("walk_end") or "").strip()
        if day and ws and we:
            try:
                if local_dt(day, we, s.get("timezone") or config.TIMEZONE) <= \
                        local_dt(day, ws, s.get("timezone") or config.TIMEZONE):
                    add("INT-DATE", s["id"], "high",
                        f"{s['id']}: walk end is not after walk start", [s["id"]])
            except (ValueError, ZoneInfoNotFoundError):
                pass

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
