"""Benchmark FieldProof against the seeded demo projects.

    python evaluate.py [iterations] [--live]

Metrics per project, averaged over N runs:
  - defect detection precision / recall   (flawed, vs manifest.json expected_rules)
  - false positives                        (clean: findings + non-supported verdicts)
  - evidence reference validity            (every cited ID must resolve)
  - verdict consistency                    (same claim -> same verdict across runs)
  - single-agent baseline agreement        (crude heuristic vs the multi-agent pipeline)

Offline mode exercises plumbing only; pass --live for real Gemini runs.
"""
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from fieldproof import cli, config, store, workflow

PROJECTS = ("flawed", "clean")
ABSENCE_TYPES = ("absence", "species_absence")


def expected_rules(project: str) -> set:
    m = Path(config.PROJECTS) / project / "manifest.json"
    return set(json.loads(m.read_text()).get("expected_rules", [])) if m.exists() else set()


def evidence_ok(run: str) -> tuple[int, int]:
    """(valid, invalid) evidence citations across findings, verdicts, challenges."""
    ok = bad = 0
    cites = [i for f in store.all_(run, "finding").values() for i in f.get("evidence", [])]
    for v in store.all_(run, "verdict").values():
        cites += v.get("evidence_for", []) + v.get("evidence_against", [])
    for ch in store.all_(run, "challenge").values():
        cites += ch.get("evidence_ids", [])
    for i in cites:
        if store.lookup(run, i) is not None:
            ok += 1
        else:
            bad += 1
    return ok, bad


def baseline_verdict(claim: dict, has_critical: bool) -> str:
    """Single-agent baseline: one-shot heuristic, no specialist agents."""
    if workflow._is_absolute_absence(claim):
        return "cannot_assess"
    if claim["type"] in ABSENCE_TYPES and has_critical:
        return "not_supported"
    return "not_supported" if has_critical and claim["type"] != "presence" \
        else "supported" if not has_critical else "partly_supported"


def score_run(run_id: str, project: str) -> dict:
    findings = list(store.all_(run_id, "finding").values())
    rules = {f["rule"] for f in findings}
    claims = store.all_(run_id, "claim")
    verdicts = store.all_(run_id, "verdict")
    critical = any(f["severity"] == "critical" for f in findings)
    agree = total = 0
    for cid, v in verdicts.items():
        if cid in claims:
            total += 1
            agree += baseline_verdict(claims[cid], critical) == v["verdict"]
    ev_ok, ev_bad = evidence_ok(run_id)
    return {
        "rules": rules,
        "n_findings": len(findings),
        "n_claims": len(claims),
        "non_supported": sum(1 for v in verdicts.values() if v["verdict"] != "supported"),
        "evidence_valid": ev_ok, "evidence_invalid": ev_bad,
        "baseline_agreement": agree / total if total else 1.0,
        "verdicts": {cid: v["verdict"] for cid, v in verdicts.items()},
        "statuses": dict(store.all_(run_id, "check_status")),
    }


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    live = "--live" in sys.argv
    n = int(args[0]) if args else 3
    offline = not live
    decide = lambda m: {"decision": "approve", "reviewer": "benchmark",
                        "acknowledge": True}

    scores = {p: [] for p in PROJECTS}
    for i in range(n):
        for p in PROJECTS:
            out = asyncio.run(cli.audit(p, offline=offline, decide=decide))
            scores[p].append(score_run(out["run_id"], p))
            print(f"run {i + 1} {p}: findings={scores[p][-1]['n_findings']} "
                  f"claims={scores[p][-1]['n_claims']}", flush=True)

    # ---- flawed: defect detection ----
    want = expected_rules("flawed")
    hit = [len(want & s["rules"]) for s in scores["flawed"]]
    precision = [len(want & s["rules"]) / max(1, len(s["rules"]))
                 for s in scores["flawed"]]
    recall = [h / max(1, len(want)) for h in hit]
    # ---- clean: false positives ----
    fp_findings = [s["n_findings"] for s in scores["clean"]]
    fp_verdicts = [s["non_supported"] for s in scores["clean"]]
    # ---- consistency & evidence ----
    def verdict_consistency(project):
        runs = scores[project]
        if len(runs) < 2:
            return 1.0
        keys = set.intersection(*(set(s["verdicts"]) for s in runs)) or set()
        same = sum(1 for s in runs[1:] for c in keys
                   if s["verdicts"].get(c) == runs[0]["verdicts"].get(c))
        return same / max(1, len(keys) * (len(runs) - 1))
    ev_bad = sum(s["evidence_invalid"] for p in PROJECTS for s in scores[p])
    agree = sum(s["baseline_agreement"] for p in PROJECTS for s in scores[p]) / \
        sum(len(scores[p]) for p in PROJECTS)

    report = {
        "iterations": n, "mode": "live" if live else "offline",
        "flawed": {
            "expected_defects": sorted(want),
            "defects_hit_per_run": hit,
            "mean_precision": sum(precision) / n,
            "mean_recall": sum(recall) / n,
        },
        "clean": {
            "false_positive_findings_per_run": fp_findings,
            "non_supported_verdicts_per_run": fp_verdicts,
        },
        "evidence": {"invalid_citations": ev_bad},
        "verdict_consistency": {p: verdict_consistency(p) for p in PROJECTS},
        "single_agent_baseline_agreement": agree,
    }
    print(json.dumps(report, indent=2))
    out = Path(config.OUTPUT) / f"benchmark_{'live' if live else 'offline'}_{n}.json"
    out.write_text(json.dumps(report, indent=2))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
