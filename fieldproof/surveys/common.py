"""Method-neutral evidence checks shared by the non-NBW modules.

These test traceability and completeness only. None of them encodes a season,
visit count, interval or other ecological threshold.
"""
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


def protocol_not_assessed(rule):
    return [checks.review("methodology", rule, "report", "medium",
                          "Season, effort and protocol conditions are not "
                          "encoded for this prototype module and were NOT "
                          "assessed; an ecologist must assess them")]
