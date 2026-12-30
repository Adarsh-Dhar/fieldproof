"""Builders for evidence-integrity prototype modules.

The shared builders here provide traceability and completeness checks.
Modules may layer sourced, module-specific checks on top via
``extra_checks`` / bespoke check functions — those cite their guidance
source in code and in ``rules/*.yaml`` and keep provisional thresholds
at review-required severity. Every module keeps
``verification_status=pending_ecologist_review`` and stays behind
``FIELDPROOF_EXPERIMENTAL_MODULES`` until a real sign-off is recorded.
"""
import re

from .. import checks
from ..ingest import records
from . import common as c
from .base import TableSpec

BINOMIAL = re.compile(r"[A-Z][a-z]+ [a-z-]+")

# Values that mean "nothing found" — never a detection.
NO_FINDING = frozenset({"", "none", "no sign", "no signs", "not detected",
                        "absent", "no evidence", "nothing found", "empty",
                        "no signs recorded"})


def table(kind, filename, required, extra=None, optional=False):
    """TableSpec whose canonical columns accept their own name plus extras."""
    aliases = {k: (k,) for k in required}
    aliases.update(extra or {})
    return TableSpec(kind, filename, frozenset(required), aliases, optional)


def survey_table():
    return table("survey", "survey_visits.csv", {"id", "survey_date"}, {
        "id": ("visit_id", "id", "survey_id"),
        "survey_date": ("visit_date", "survey_date"),
        "surveyor": ("surveyor", "surveyor_id", "observer_id"),
        "method": ("method", "survey_method"),
        "conditions": ("conditions", "weather_notes", "conditions_desc")})


def _prefix(cfg):
    return cfg["prefix"]


def _kinds(cfg):
    kinds = []
    if cfg.get("unit"):
        kinds.append(cfg["unit"]["kind"])
    if cfg.get("survey", True):
        kinds.append("survey")
    kinds.append(cfg["record"]["kind"])
    return kinds


def _detection(rec, cfg):
    """Fields whose non-empty, non-negative value records a detection."""
    spec = cfg.get("presence")
    if not spec:
        return False
    for field in spec["fields"]:
        value = c.val(rec, field).lower()
        if value and value not in spec.get("negatives", NO_FINDING):
            return True
    return False


def coverage(cfg):
    def fn(run):
        P = _prefix(cfg)
        out = c.empty_tables(run, "coverage", f"{P}-EVIDENCE-PRESENT",
                             _kinds(cfg))
        unit = cfg.get("unit")
        if unit:
            out += c.locations(run, unit["kind"], f"{P}-LOCATION",
                               allow_grid_ref=True)
            fk = cfg["record"].get("unit_fk")
            if fk:
                linked = {c.val(r, fk)
                          for r in records(run, cfg["record"]["kind"])}
                out += [checks.review(
                    "coverage", f"{P}-UNIT-COVERAGE", u["id"], "medium",
                    f"{u['id']}: no recorded check and no recorded exclusion "
                    "reason; ecologist to confirm coverage",
                    [u["id"]])
                    for u in records(run, unit["kind"])
                    if c.src(u) not in linked
                    and not c.val(u, "exclusion_reason")]
        rec = cfg["record"]
        if rec.get("location"):
            out += c.locations(run, rec["kind"], f"{P}-LOCATION")
        return out
    return fn


def timing(cfg):
    def fn(run):
        P = _prefix(cfg)
        rec = cfg["record"]
        out = []
        if cfg.get("survey", True):
            out += c.visit_dates(run, f"{P}-CHRONOLOGY")
            if rec.get("visit_fk"):
                out += c.matches_visit_date(
                    run, f"{P}-CHRONOLOGY", rec["kind"], rec["date_field"],
                    rec["visit_fk"])
        unit = cfg.get("unit")
        if unit and unit.get("established") and rec.get("unit_fk"):
            units = {c.src(u): u for u in records(run, unit["kind"])}
            field = unit["established"]
            label = unit.get("label", "unit")
            for r in records(run, rec["kind"]):
                u = units.get(c.val(r, rec["unit_fk"]))
                if u is None:
                    continue
                established = c.parse_date(u.get(field))
                day = c.parse_date(r.get(rec["date_field"]))
                if established and day and day < established:
                    out.append(checks.finding(
                        "timing", f"{P}-CHRONOLOGY", r["id"], "high",
                        f"{r['id']}: recorded before the {label} was "
                        "established", [r["id"], u["id"]]))
        extra = cfg.get("extra_timing")
        if extra:
            out += extra(run)
        return out
    return fn


def methodology(cfg):
    def fn(run):
        P = _prefix(cfg)
        rec = cfg["record"]
        out = []
        if cfg.get("survey", True):
            out += c.required_values(
                run, "methodology", f"{P}-VISIT-DOC", "survey",
                ("surveyor", "method"))
        out += c.required_values(
            run, "methodology", f"{P}-RECORD-DOC", rec["kind"],
            rec.get("doc_fields", ()), rec.get("doc_severity", "medium"))
        docs = {f"{P}-REPORT-LIMITATIONS": (
                    "survey limitations", ("limitation", "constraint",
                                           "deviation"))}
        docs.update({f"{P}-{suffix}": spec
                     for suffix, spec in cfg.get("report_docs", {}).items()})
        out += c.report_documents(run, docs)
        # cfg["not_assessed"] may name a narrowed residual rule id plus the
        # specifics that remain unassessed; without it no blanket gap is
        # emitted because sourced protocol checks are encoded per module.
        residual = cfg.get("not_assessed")
        if residual:
            rule_id, _, what = residual.partition(":")
            out += c.protocol_not_assessed(rule_id.strip(), what.strip())
        return out
    return fn


def integrity(cfg):
    def fn(run):
        P = _prefix(cfg)
        rec = cfg["record"]
        out = c.unique_ids(run, f"{P}-ID", _kinds(cfg))
        parents = []
        unit = cfg.get("unit")
        if unit and rec.get("unit_fk"):
            parents.append((rec["kind"], rec["unit_fk"], unit["kind"]))
        if cfg.get("survey", True) and rec.get("visit_fk"):
            parents.append((rec["kind"], rec["visit_fk"], "survey"))
        parents += cfg.get("extra_links", ())
        for child, fk, parent in parents:
            out += c.links(run, f"{P}-LINK", child, fk, parent)
        taxon = cfg.get("taxon")
        if taxon and taxon.get("field"):
            from . import taxonomy
            accepted = taxon.get("known")
            field = taxon["field"]
            for r in records(run, rec["kind"]):
                name = c.val(r, field)
                if not name:
                    continue
                res = taxonomy.resolve(
                    name, accepted if taxon["mode"] == "known" else None)
                bad = (res["status"] == "malformed"
                       or (taxon["mode"] == "known"
                           and res["status"] == "unresolved"))
                if bad:
                    out.append(checks.review(
                        "integrity", f"{P}-TAXON", r["id"], "low",
                        f"{r['id']}: taxon is unrecognised; ecologist to "
                        "verify", [r["id"]]))
        if rec.get("count_field"):
            for r in records(run, rec["kind"]):
                count = c.val(r, rec["count_field"])
                if count and not count.isdigit():
                    out.append(checks.finding(
                        "integrity", f"{P}-COUNT", r["id"], "medium",
                        f"{r['id']}: count is not a whole number", [r["id"]]))
        if rec.get("dedupe"):
            seen = {}
            for r in records(run, rec["kind"]):
                key = tuple(c.val(r, f) for f in rec["dedupe_fields"])
                if key in seen:
                    out.append(checks.review(
                        "integrity", f"{P}-DUPLICATE", r["id"], "low",
                        f"{r['id']} may duplicate {seen[key]}",
                        [r["id"], seen[key]]))
                seen.setdefault(key, r["id"])
        if cfg.get("presence"):
            hits = [r["id"] for r in records(run, rec["kind"])
                    if _detection(r, cfg)]
            if hits:
                out.append(checks.review(
                    "integrity", f"{P}-PRESENCE-RECORDED", "site", "critical",
                    f"{len(hits)} record(s) carry a detection; non-detection "
                    "wording must be checked", hits))
        return out
    return fn


def checks_for(cfg):
    out = {"coverage": coverage(cfg), "timing": timing(cfg),
           "methodology": methodology(cfg), "integrity": integrity(cfg)}
    # Modules may attach bespoke, sourced checks to a node:
    #   "extra_checks": {"methodology": fn}  (fn(run) -> [findings])
    for node, fn in (cfg.get("extra_checks") or {}).items():
        base = out[node]

        def wrapped(run, base=base, fn=fn):
            return base(run) + fn(run)
        out[node] = wrapped
    return out
