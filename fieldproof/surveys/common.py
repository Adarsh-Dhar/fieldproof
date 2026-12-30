"""Method-neutral evidence checks shared by the non-NBW modules.

These test traceability and completeness only. Protocol thresholds that do
encode sourced ecological requirements live in the per-module check
functions, each citing its guidance source in the module rulebook.
"""
import re
from datetime import date, datetime

from shapely.geometry import Point
from shapely.ops import unary_union

from .. import checks, store
from ..ingest import records


def src(rec) -> str:
    return str(rec.get("source_id") or "").strip()


def val(rec, key) -> str:
    return str(rec.get(key) or "").strip()


def parse_date(value):
    """ISO date or datetime -> date; None when blank or unreadable."""
    try:
        return datetime.fromisoformat(str(value).strip()).date()
    except ValueError:
        return None


def parse_dt(value):
    """ISO date or datetime -> datetime; None when blank or unreadable."""
    try:
        return datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None


def empty_tables(run, node, rule, kinds):
    return [checks.unknown(node, rule, "site",
                           f"No {k} records were supplied; nothing can be "
                           "concluded from their absence")
            for k in kinds if not records(run, k)]


def required_values(run, node, rule, kind, fields, severity="medium"):
    out = []
    for r in records(run, kind):
        missing = [f for f in fields if not val(r, f)]
        if missing:
            out.append(checks.nodoc(node, rule, r["id"], severity,
                       f"{r['id']}: not recorded: {', '.join(missing)}", [r["id"]]))
    return out


def unique_ids(run, rule, kinds):
    out = []
    for kind in kinds:
        for r in records(run, kind):
            if r.get("generated_id") or r.get("duplicate_id"):
                out.append(checks.finding("integrity", rule, r["id"], "high",
                           f"{r['id']}: {kind} ID is empty or reused", [r["id"]]))
    return out


def links(run, rule, child, fk, parent, node="integrity"):
    """Every child row must name one existing parent row."""
    known = {src(p) for p in records(run, parent)} - {""}
    return [checks.finding(node, rule, r["id"], "high",
                           f"{r['id']}: {fk} {val(r, fk)!r} does not match any "
                           f"{parent} record", [r["id"]])
            for r in records(run, child) if val(r, fk) not in known]


def site_polygon(run):
    """(polygon or None, findings) from boundary.geojson, in WGS84."""
    data = (store.get(run, "meta", "geo") or {}).get("boundary")
    out = []
    if data is None:
        return None, out
    geoms = checks._valid_geoms(data, "COMMON-GEO", "boundary", "coverage", out)
    return (unary_union(geoms) if geoms else None), out


def locations(run, kind, rule, allow_grid_ref=False):
    """Coordinates are present, in range and inside the site boundary."""
    site, out = site_polygon(run)
    if site is None:
        out.append(checks.unknown("coverage", rule, "site",
                   "No usable site boundary; locations cannot be checked"))
    for r in records(run, kind):
        lat, lon = checks.number(r.get("lat")), checks.number(r.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90
                                              and -180 <= lon <= 180):
            if not (allow_grid_ref and val(r, "grid_reference")):
                out.append(checks.finding("coverage", rule, r["id"], "medium",
                           f"{r['id']}: missing or unusable coordinates", [r["id"]]))
        elif site is not None and not site.covers(Point(lon, lat)):
            out.append(checks.review("coverage", rule, r["id"], "medium",
                       f"{r['id']} lies outside the site boundary", [r["id"]]))
    return out


def visit_dates(run, rule):
    meta = store.get(run, "meta", "project") or {}
    as_of = parse_date(meta.get("as_of")) or date.today()
    out = []
    for v in records(run, "survey"):
        day = parse_date(v.get("survey_date"))
        if day is None:
            out.append(checks.unknown("timing", rule, v["id"],
                       f"{v['id']}: visit date is unreadable", [v["id"]]))
        elif day > as_of:
            out.append(checks.finding("timing", rule, v["id"], "high",
                       f"{v['id']}: visit date is after the assessment date",
                       [v["id"]]))
    return out


def matches_visit_date(run, rule, kind, date_field, visit_field="survey_id"):
    visits = {src(v): v for v in records(run, "survey")}
    out = []
    for r in records(run, kind):
        visit = visits.get(val(r, visit_field))
        day = parse_date(r.get(date_field))
        if not val(r, date_field) or visit is None:
            continue
        if day is None:
            out.append(checks.unknown("timing", rule, r["id"],
                       f"{r['id']}: {date_field} is unreadable", [r["id"]]))
        elif day != parse_date(visit.get("survey_date")):
            out.append(checks.finding("timing", rule, r["id"], "high",
                       f"{r['id']}: {date_field} differs from the visit date",
                       [r["id"], visit["id"]]))
    return out


def in_window(day: date, start, end) -> bool:
    """Inclusive (month, day) window within one calendar year."""
    return start <= (day.month, day.day) <= end


def season(run, rule, start_md, end_md, description,
           severity="medium"):
    """Review finding per visit outside a sourced survey window."""
    out = []
    for v in records(run, "survey"):
        day = parse_date(v.get("survey_date"))
        if day is not None and not in_window(day, start_md, end_md):
            out.append(checks.review(
                "methodology", rule, v["id"], severity,
                f"{v['id']}: visit outside {description}; confirm the "
                "survey purpose allows it", [v["id"]]))
    return out


def conditions_recorded(run, rule, kinds=("survey",)):
    """Each visit should record weather or survey conditions."""
    out = []
    for kind in kinds:
        for v in records(run, kind):
            if not (val(v, "conditions") or val(v, "weather_notes")):
                out.append(checks.review(
                    "methodology", rule, v["id"], "medium",
                    f"{v['id']}: no survey conditions recorded; sign and "
                    "count detectability is weather-dependent",
                    [v["id"]]))
    return out


def report_documents(run, rules):
    """Keyword presence only; a miss is a question, never a failure."""
    text = "\n".join(p["text"] for p in records(run, "page")).lower()
    if not text.strip():
        return [checks.unknown("methodology", next(iter(rules)), "report",
                               "Report contains no extractable text")]
    return [checks.review("methodology", rule, "report", "medium",
                          f"The report does not appear to document {what}; "
                          "ecologist to confirm")
            for rule, (what, phrases) in rules.items()
            if not any(p in text for p in phrases)]


def protocol_not_assessed(rule, what=""):
    detail = f" ({what})" if what else ""
    return [checks.review("methodology", rule, "report", "medium",
                          "Part of the survey protocol is not assessed"
                          f"{detail}; an ecologist must assess it")]


TEMP_RE = re.compile(r"(\d+(?:\.\d+)?)\s*°?\s*C\b", re.IGNORECASE)

# Free-text conditions that make sign/count detection unreliable. Kept
# deliberately narrow: only unambiguous adverse terms, never "dry"/"light".
WET_RE = re.compile(r"\b(rain|raining|rainfall|wet|shower|flood|flooding|"
                    r"storm|snow|sleet|monsoon)\b", re.IGNORECASE)
WIND_RE = re.compile(r"\b(heavy|strong|gale|storm).{0,12}wind|"
                     r"\bwindy\b|\bhigh wind\b", re.IGNORECASE)
SUNNY_RE = re.compile(r"\b(sun|sunny|sunshine|clear|bright)\b|"
                      r"\d+\s*%", re.IGNORECASE)
CLOUDY_RE = re.compile(r"\b(cloud|cloudy|overcast|grey|gray| dull)\b",
                       re.IGNORECASE)


def conditions_text(rec) -> str:
    """All recorded condition/weather text on a visit or weather record."""
    return " ".join(str(rec.get(k) or "")
                    for k in ("conditions", "weather_notes", "conditions_desc",
                              "weather"))


def temperature_c(text: str):
    """First 'NN C'/'NN°C' reading in free text; None when absent."""
    m = TEMP_RE.search(text or "")
    return float(m.group(1)) if m else None


def record_temperature(run, visit):
    """Structured temperature field first, then free-text conditions."""
    for key in ("air_temperature_c", "temperature_c", "air_temp", "temp_c",
                "water_temperature"):
        n = checks.number(visit.get(key))
        if n is not None:
            return n
    return temperature_c(conditions_text(visit))
