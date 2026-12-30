"""Per-module evaluation on the synthetic evidence packs.

Runs every registered survey module's synthetic pack through an offline
audit and reports software-behaviour metrics only: rule coverage, findings
by status, verdicts, and evidence-citation validity. These are NOT measures
of ecological accuracy and issue no approvals — every run stops pending at
the human-review gate. Evidence sets that fail the readiness/ingestion gate
are recorded as ``protective_block`` outcomes, not errors.

    python scripts/evaluate_modules.py [--output runs/module-eval]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fieldproof import cli, config, readiness, store
from fieldproof.surveys.registry import MODULES
from fieldproof.surveys.rulebooks import load_rulebook

# pack name -> module id (tests/surveys/packs.py PACKS keys)
PACKS = {
    "gcn": "england.gcn_edna",
    "reptile": "england.reptile_presence_absence",
    "bird": "england.breeding_bird_site_survey",
    "badger": "england.badger_sett_survey",
    "dormouse": "england.dormouse_nest_tube",
    "otter": "england.otter_survey",
    "vole": "england.water_vole_survey",
    "butterfly": "england.butterfly_transect",
    "pollinator": "england.pollinator_survey",
    "fish": "england.freshwater_fish_survey",
    "macro": "england.macroinvertebrate_survey",
}

def evaluate_pack(name: str, module_id: str, tmp: Path,
                  variant: str = "clean") -> dict:
    from tests.surveys import packs

    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    project = packs.make(name, variant=variant)
    base = {"pack": name, "variant": variant, "module_id": module_id}

    # Readiness gate first: an evidence set that cannot even be ingested
    # (e.g. the "incomplete" variant's dropped required file) is a
    # protective block, measured as such — not an evaluation error.
    ready = readiness.inspect_project(project)
    if ready.get("status") == "blocked":
        blockers = [c.get("message") for c in ready.get("checks", [])
                    if c.get("status") == "blocker"]
        return {**base, "outcome": "protective_block",
                "decision": "blocked", "run_id": None,
                "protective_blockers": blockers}

    # No automatic approval for ANY variant: every run stops pending at
    # the human-review gate. An offline scorecard must never manufacture
    # a review that did not happen.
    out = asyncio.run(cli.audit(project, offline=True))
    run_id = out["run_id"]

    findings = list(store.all_(run_id, "finding").values())
    verdicts = list(store.all_(run_id, "verdict").values())
    claims = list(store.all_(run_id, "claim").values())
    rulebook_ids = {r["id"] for r in load_rulebook(module_id)["rules"]}

    det_nodes = {"coverage", "timing", "methodology", "integrity"}
    emitted = {f["rule"] for f in findings
               if f.get("node") in det_nodes and f.get("rule") != "NOT-RUN"}
    bad_citations = [f["id"] for f in findings
                     if any(store.lookup(run_id, str(e)) is None
                            for e in f.get("evidence", []) or [])]
    supported_no_evidence = [
        cid for cid, v in store.all_(run_id, "verdict").items()
        if v.get("verdict") == "supported"
        and not any(store.lookup(run_id, str(e)) is not None
                    for e in v.get("evidence_for") or [])]

    return {
        **base,
        "outcome": "completed",
        "run_id": run_id,
        "decision": out.get("decision"),
        "rulebook_rules": len(rulebook_ids),
        "rules_emitted": sorted(emitted),
        "rulebook_coverage": sorted(emitted & rulebook_ids),
        "rules_not_in_rulebook": sorted(emitted - rulebook_ids - {"CLAIM"}),
        "finding_count": len(findings),
        "findings_by_status": _count(f["status"] for f in findings),
        "failed_deterministic": [
            {"rule": f["rule"], "node": f["node"], "message": f["message"]}
            for f in findings
            if f.get("node") in det_nodes and f["status"] == "failed"],
        "claim_count": len(claims),
        "verdict_counts": _count(v.get("verdict") for v in verdicts),
        "supported_without_evidence": supported_no_evidence,
        "findings_with_unresolvable_citations": bad_citations,
        "check_status": {k: _check_status(run_id, k)
                         for k in ("coverage", "timing", "methodology",
                                   "integrity")},
    }


def _check_status(run_id: str, node: str) -> dict:
    """Real per-node check status from the run's check_status store.

    The workflow records ``{node}_check`` ("ran" / "not_run" /
    "incomplete") and, when findings were rejected for invalid evidence,
    ``{node}_validation`` (a human-readable reason). A node that never
    reported is explicitly ``not_run`` — never a silent null.
    """
    state = store.get(run_id, "check_status", f"{node}_check")
    reason = store.get(run_id, "check_status", f"{node}_validation")
    if state is None:
        return {"status": "not_run",
                "reason": "check node did not report a status"}
    out = {"status": state}
    if reason:
        out["reason"] = reason
    return out


def _count(values) -> dict:
    out: dict[str, int] = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return out


EXPECTATIONS_PATH = (Path(__file__).resolve().parents[1]
                     / "tests" / "surveys" / "expectations.yaml")

# Rule ids that are legitimately emitted outside a module's own rulebook.
GENERIC_RULES = {"CLAIM", "NOT-RUN"}


def load_expectations(path: Path = EXPECTATIONS_PATH) -> dict:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def assess(result: dict, expectation: dict | None,
           rulebook_ids: set) -> dict:
    """Assert one case against its expectation manifest entry.

    Returns the assertion list; each entry is
    ``{name, passed, detail}``. A case with no manifest entry fails the
    ``expectation_declared`` assertion — every executed case must have
    an explicit expected outcome.
    """
    checks = []

    def check(name, passed, detail=""):
        checks.append({"name": name, "passed": bool(passed),
                       "detail": detail})

    if result.get("outcome") == "error" or "error" in result:
        check("no_unexpected_error", False, result.get("error", ""))
        return checks

    exp = expectation or {}
    check("expectation_declared", expectation is not None,
          "no entry in expectations.yaml" if expectation is None else "")

    expected_outcome = exp.get("outcome")
    if expected_outcome:
        check("outcome", result.get("outcome") == expected_outcome,
              f"expected {expected_outcome}, got {result.get('outcome')}")

    if result.get("outcome") == "protective_block":
        check("decision_blocked", result.get("decision") == "blocked",
              f"got {result.get('decision')}")
        blockers = result.get("protective_blockers") or []
        expected_files = exp.get("expected_blocker_files") or []
        if expected_files:
            text = " ".join(str(b) for b in blockers)
            missing = [f for f in expected_files if f not in text]
            check("expected_blockers", not missing,
                  f"missing blocker evidence for {missing}" if missing
                  else "")
        return checks

    if result.get("outcome") != "completed":
        return checks

    check("decision_pending", result.get("decision") == "pending",
          f"completed run ended {result.get('decision')!r}; every run "
          "must stop pending at the human-review gate")

    emitted = set(result.get("rules_emitted") or [])
    for rid in exp.get("must_emit_rules") or []:
        check(f"must_emit:{rid}", rid in emitted,
              "rule not emitted" if rid not in emitted else "")
    for rid in exp.get("must_not_emit_rules") or []:
        check(f"must_not_emit:{rid}", rid not in emitted,
              "forbidden rule emitted" if rid in emitted else "")

    foreign = sorted(r for r in emitted - rulebook_ids - GENERIC_RULES)
    check("no_foreign_module_rules", not foreign,
          f"rules outside this module's rulebook: {foreign}" if foreign
          else "")

    max_failed = exp.get("max_failed_deterministic", 0)
    n_failed = len(result.get("failed_deterministic") or [])
    check("failed_deterministic_budget", n_failed <= max_failed,
          f"{n_failed} failed deterministic findings "
          f"(max {max_failed})")

    max_bad = exp.get("max_bad_citations", 0)
    n_bad = len(result.get("findings_with_unresolvable_citations") or [])
    check("citation_budget", n_bad <= max_bad,
          f"{n_bad} findings cite unresolvable evidence (max {max_bad})")

    statuses = result.get("check_status") or {}
    for node in ("coverage", "timing", "methodology", "integrity"):
        entry = statuses.get(node) or {}
        state = entry.get("status")
        ok = state in ("ran", "success", "partial", "not_run")
        if state == "not_run":
            ok = bool(entry.get("reason"))
        check(f"check_status:{node}", ok,
              f"status {state!r}" + (f" — {entry.get('reason')}"
                                     if entry.get("reason") else ""))

    expected_verdicts = exp.get("claim_verdict_in")
    if expected_verdicts:
        counts = result.get("verdict_counts") or {}
        hit = any(counts.get(v) for v in expected_verdicts)
        check("claim_verdict", hit,
              f"expected one of {expected_verdicts}, got {counts}")

    return checks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="runs/module-eval")
    ap.add_argument("--packs", default="",
                    help="comma-separated pack names (default: all)")
    ap.add_argument("--variants", default="",
                    help="comma-separated variants (default: all)")
    args = ap.parse_args()

    wanted = set(args.packs.split(",")) if args.packs else set(PACKS)
    unknown = wanted - set(PACKS)
    if unknown:
        raise SystemExit(f"unknown packs: {sorted(unknown)}")
    from tests.surveys import packs as _packs
    vwanted = (set(args.variants.split(",")) if args.variants
               else set(_packs.VARIANTS))
    unknown_v = vwanted - set(_packs.VARIANTS)
    if unknown_v:
        raise SystemExit(f"unknown variants: {sorted(unknown_v)}")

    results = []
    for name in sorted(PACKS):
        if name not in wanted:
            continue
        module_id = PACKS[name]
        if module_id not in MODULES:
            raise SystemExit(f"{name}: {module_id} not registered")
        for variant in sorted(vwanted):
            with tempfile.TemporaryDirectory() as raw:
                # resolve(): macOS /var -> /private/var symlink breaks
                # project_dir() containment (same fix as
                # evaluation/harness.py)
                tmp = Path(raw).resolve()
                try:
                    results.append(evaluate_pack(name, module_id, tmp,
                                                  variant))
                except Exception as exc:  # report, don't abort the batch
                    msg = f"{type(exc).__name__}: {exc}"
                    entry = {"pack": name, "variant": variant,
                             "module_id": module_id}
                    # A failure at ingestion is the protective gate
                    # working, not a broken evaluation.
                    if "missing required file" in msg \
                            or "missing required" in msg:
                        entry.update({"outcome": "protective_block",
                                      "decision": "blocked",
                                      "error": msg})
                    else:
                        entry.update({"outcome": "error", "error": msg})
                    results.append(entry)
        print(f"{name}: done", flush=True)

    expectations = load_expectations()
    rulebooks = {mid: {r["id"] for r in load_rulebook(mid)["rules"]}
                 for mid in set(PACKS.values())}
    for r in results:
        key = f"{r.get('pack')}.{r.get('variant', 'clean')}"
        exp = (expectations.get(r.get("pack")) or {}).get(
            r.get("variant", "clean"))
        assertions = assess(r, exp, rulebooks.get(r.get("module_id"), set()))
        r["case_id"] = key
        r["assertions"] = assertions
        r["expectations_passed"] = all(a["passed"] for a in assertions)
        r["unexpected_errors"] = [a["detail"] for a in assertions
                                  if not a["passed"]]

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"module-eval-{stamp}.json"
    md_path = out_dir / f"module-eval-{stamp}.md"
    payload = {
        "generated_at": stamp,
        "scope": "synthetic packs x variants, offline audits; "
                 "software behaviour only; no approvals issued — all "
                 "completed runs end pending at human review",
        "variants": sorted(vwanted),
        "outcome_counts": _count(r.get("outcome", "error") for r in results),
        "expectation_counts": _count(
            "passed" if r.get("expectations_passed") else "failed"
            for r in results),
        "results": results,
    }
    json_path.write_text(json.dumps(payload, indent=2))
    md_path.write_text(_markdown(results))
    print(f"wrote {json_path}\nwrote {md_path}")
    failed = [r["case_id"] for r in results
              if not r.get("expectations_passed")]
    if failed:
        print(f"EXPECTATION FAILURES ({len(failed)}):")
        for cid in failed:
            print(f"  {cid}")
        return 1
    return 0


def _markdown(results: list[dict]) -> str:
    lines = ["# Module evaluation (synthetic packs)", "",
             "Software-behaviour metrics on synthetic evidence packs; "
             "not ecological accuracy and no approvals issued.", "",
             "| pack | variant | module | decision | rules emitted | "
             "failed det. findings | verdicts | bad citations | "
             "expectations |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        exp = "PASS" if r.get("expectations_passed") else "FAIL"
        if r.get("outcome") == "protective_block":
            lines.append(f"| {r['pack']} | {r.get('variant', '-')} | "
                         f"{r['module_id']} | BLOCKED (protective) | — | "
                         f"— | — | — | {exp} |")
            continue
        if "error" in r or r.get("outcome") == "error":
            lines.append(f"| {r['pack']} | {r.get('variant', '-')} | "
                         f"{r['module_id']} | ERROR | — | — | — | — | "
                         f"{exp} |")
            continue
        lines.append(
            f"| {r['pack']} | {r['variant']} | {r['module_id']} | "
            f"{r['decision']} | "
            f"{len(r['rules_emitted'])} | {len(r['failed_deterministic'])} | "
            f"{r['verdict_counts']} | "
            f"{len(r['findings_with_unresolvable_citations'])} | {exp} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
