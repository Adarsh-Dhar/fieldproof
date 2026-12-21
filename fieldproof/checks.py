"""The deterministic checks. These results cannot be changed by any model."""
import hashlib
import math
import re
from datetime import date, datetime, timedelta

import yaml
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import transform, unary_union

from . import config, store
from .ingest import records


def rules() -> dict:
    return yaml.safe_load(config.RULES.read_text())["rules"]


def finding(node, rule, subject, severity, message, evidence=(), status="fail") -> dict:
    fid = "F-" + hashlib.sha1(f"{node}|{rule}|{subject}".encode()).hexdigest()[:8]
    return {"id": fid, "node": node, "rule": rule, "subject": subject, "severity": severity,
            "status": status, "message": message, "evidence": list(evidence)}


def unknown(node, rule, subject, message, evidence=()):
    return finding(node, rule, subject, "high", message, evidence, status="cannot_assess")


def number(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _projector(geom):
    c = geom.centroid
    epsg = (32600 if c.y >= 0 else 32700) + int((c.x + 180) // 6) + 1
    t = Transformer.from_crs(4326, epsg, always_xy=True)
    return lambda g: transform(t.transform, g)


def coverage(run: str) -> list[dict]:
    r, geo, out = rules(), store.get(run, "meta", "geo"), []
    if "boundary" not in geo or "survey_tracks" not in geo:
        return [unknown("coverage", "COV-MIN", "site", "Boundary or survey tracks file is missing")]
    geoms = lambda g: [shape(f["geometry"]) for f in g["features"]]
    boundary = unary_union(geoms(geo["boundary"]))
    to_m = _projector(boundary)
    site = to_m(boundary)
    covered = unary_union([to_m(g).buffer(r["COV-BUFFER"]["value"])
                           for g in geoms(geo["survey_tracks"])])
    share = site.intersection(covered).area / site.area
    if share < r["COV-MIN"]["value"]:
        gap_ha = site.difference(covered).area / 10_000
        out.append(finding("coverage", "COV-MIN", "site", "critical",
                           f"Only {share:.0%} of the site is covered; {gap_ha:.1f} ha not surveyed"))
    for o in records(run, "observation"):
        lat, lon, unc = number(o["lat"]), number(o["lon"]), number(o["uncertainty_m"])
        if lat is None or lon is None:
            out.append(finding("coverage", "COV-PRECISION", o["id"], "medium",
                               f"{o['id']} has no location", [o["id"]]))
            continue
        if not site.contains(to_m(Point(lon, lat))):
            out.append(finding("coverage", "COV-BOUNDARY", o["id"], "medium",
                               f"{o['id']} lies outside the site boundary", [o["id"]]))
        if unc is None or unc > r["COV-PRECISION"]["value"]:
            out.append(finding("coverage", "COV-PRECISION", o["id"], "low",
                               f"{o['id']} location is imprecise or unstated", [o["id"]]))
    if "report_boundary" in geo:
        other = to_m(unary_union(geoms(geo["report_boundary"])))
        diff = site.symmetric_difference(other).area / site.area
        if diff > 0.01:
            out.append(finding("coverage", "COV-BOUNDARY", "report_boundary", "high",
                               f"Report boundary differs from project boundary by {diff:.0%}"))
    return out


def sunset(day: date, lat: float, lon: float, utc_offset_h: float) -> datetime:
    """NOAA approximation, accurate to a few minutes. Not valid in polar day or night."""
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    p = math.radians(lat)
    h = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(p) * math.cos(dec))
                               - math.tan(p) * math.tan(dec)))
    minutes = 720 - 4 * (lon - h) - eq + utc_offset_h * 60
    return datetime.combine(day, datetime.min.time()) + timedelta(minutes=minutes)


def timing(run: str) -> list[dict]:
    r, meta, out = rules(), store.get(run, "meta", "project"), []
    events = records(run, "survey")
    today = date.fromisoformat(meta.get("as_of") or date.today().isoformat())
    lo, hi = r["TIM-WINDOW"]["value"]
    in_window = []
    for e in events:
        eid = e["id"]
        def add(rule, sev, msg):
            out.append(finding("timing", rule, eid, sev, f"{eid}: {msg}", [eid]))
        try:
            day = date.fromisoformat(e["date"])
            start = datetime.fromisoformat(f"{e['date']}T{e['start']}")
        except ValueError:
            out.append(unknown("timing", "TIM-WINDOW", eid, f"{eid}: date or start unreadable", [eid]))
            continue
        if lo <= day.month <= hi:
            in_window.append(day)
        else:
            add("TIM-WINDOW", "high", f"visit on {day} is outside the survey window")
        late = (start - sunset(day, meta["lat"], meta["lon"], meta["utc_offset"])).total_seconds() / 60
        if late > r["TIM-START"]["value"]:
            add("TIM-START", "medium", f"started {late:.0f} minutes after sunset")
        if (day.year - today.year) * -12 + (today.month - day.month) > r["TIM-AGE"]["value"]:
            add("TIM-AGE", "high", "data is older than the allowed age")
        for field, rule, ok, label in (
                ("duration_min", "TIM-DURATION", lambda v, lim: v >= lim, "duration (min)"),
                ("temp_c", "TIM-TEMP", lambda v, lim: v >= lim, "temperature (C)"),
                ("wind_ms", "TIM-WIND", lambda v, lim: v <= lim, "wind (m/s)"),
                ("rain_mm", "TIM-RAIN", lambda v, lim: v <= lim, "rain (mm/h)")):
            v = number(e[field])
            if v is None:
                out.append(unknown("timing", rule, eid, f"{eid}: {label} not recorded", [eid]))
            elif not ok(v, r[rule]["value"]):
                add(rule, "medium", f"{label} {v:g} breaches the limit {r[rule]['value']}")
    days = sorted(in_window)
    if len(days) < r["TIM-VISITS"]["value"]:
        out.append(finding("timing", "TIM-VISITS", "site", "critical",
                           f"{len(days)} visit(s) inside the window; {r['TIM-VISITS']['value']} required",
                           [e["id"] for e in events]))
    for a, b in zip(days, days[1:]):
        if (b - a).days < r["TIM-INTERVAL"]["value"]:
            out.append(finding("timing", "TIM-INTERVAL", f"{a}/{b}", "medium",
                               f"Visits {a} and {b} are too close together"))
    return out


def methodology(run: str) -> list[dict]:
    fields = rules()["MET-FIELDS"]["value"]
    return [finding("methodology", "MET-FIELDS", f"{e['id']}:{f}", "high",
                    f"{e['id']}: {f} is not documented", [e["id"]])
            for e in records(run, "survey") for f in fields if not e[f].strip()]


def integrity(run: str) -> list[dict]:
    out, meta, seen = [], store.get(run, "meta", "project"), {}
    obs = records(run, "observation")
    surveys = {e["id"]: e for e in records(run, "survey")}
    ids = {o["id"] for o in obs} | set(surveys)

    def add(rule, subject, sev, msg, ev=()):
        out.append(finding("integrity", rule, subject, sev, msg, ev))

    for o in obs:
        key = (o["species"].lower(), o["datetime"], o["lat"], o["lon"])
        if key in seen:
            add("INT-DUP", o["id"], "low", f"{o['id']} duplicates {seen[key]}", [o["id"], seen[key]])
        seen.setdefault(key, o["id"])
        if o.get("duplicate_id"):
            add("INT-ID", o["id"], "medium", f"Record ID reused or empty: {o['id']}", [o["id"]])
        event = surveys.get(o["survey_id"])
        if not event:
            add("INT-REF", o["id"], "high", f"{o['id']} points to unknown survey {o['survey_id']!r}",
                [o["id"]])
        else:
            try:
                when = datetime.fromisoformat(o["datetime"])
                start = datetime.fromisoformat(f"{event['date']}T{event['start']}")
                end = start + timedelta(minutes=float(event["duration_min"]))
                if not start <= when <= end:
                    add("INT-DATE", o["id"], "high", f"{o['id']} was logged outside visit {event['id']}",
                        [o["id"], event["id"]])
            except ValueError:
                add("INT-DATE", o["id"], "medium", f"{o['id']}: date cannot be verified", [o["id"]])
        if o["photo"] and o["photo"] not in meta["photos"]:
            add("INT-PHOTO", o["id"], "medium", f"{o['id']} cites missing photo {o['photo']}", [o["id"]])
    for page in records(run, "page"):
        for ref in sorted(set(re.findall(r"\b(?:OBS|SV)-\d+\b", page["text"])) - ids):
            add("INT-REF", ref, "critical", f"Report page {page['page']} cites {ref}, which does not exist",
                [f"DOC-p{page['page']}"])
    return out


CHECKS = {"coverage": coverage, "timing": timing, "methodology": methodology, "integrity": integrity}
