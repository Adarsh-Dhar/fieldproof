"""Acceptance harness tests: the module evaluator must assert real
expectations, not just count executions."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "scripts" / "evaluate_modules.py"
EXPECT = ROOT / "tests" / "surveys" / "expectations.yaml"


def test_expectations_manifest_covers_every_pack_and_variant():
    """Every pack x variant the evaluator can run must have an explicit
    expectation entry — no silently unasserted cases."""
    import yaml
    from tests.surveys import packs
    data = yaml.safe_load(EXPECT.read_text())
    for pack in packs.PACKS:
        assert pack in data, f"{pack}: missing expectations"
        for variant in packs.VARIANTS:
            assert variant in data[pack], \
                f"{pack}.{variant}: missing expectation"
            assert data[pack][variant].get("outcome") in (
                "completed", "protective_block"), \
                f"{pack}.{variant}: bad outcome"


def test_evaluator_assertions_unit():
    """assess() flags missing expectations, foreign rules and bad
    statuses without needing a full audit run."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import evaluate_modules as ev

    result = {
        "pack": "gcn", "variant": "clean", "module_id": "england.gcn_edna",
        "outcome": "completed", "decision": "pending",
        "rules_emitted": ["GCN-CHRONOLOGY"],
        "failed_deterministic": [],
        "findings_with_unresolvable_citations": [],
        "check_status": {n: {"status": "ran"} for n in
                         ("coverage", "timing", "methodology", "integrity")},
        "verdict_counts": {"supported": 1},
    }
    exp = {"outcome": "completed", "decision": "pending",
           "must_emit_rules": ["GCN-CHRONOLOGY"],
           "max_failed_deterministic": 0, "max_bad_citations": 0}
    checks = ev.assess(result, exp, {"GCN-CHRONOLOGY"})
    assert all(c["passed"] for c in checks), checks

    # A foreign-module rule must fail.
    bad = dict(result, rules_emitted=["GCN-CHRONOLOGY", "REP-SEASON"])
    checks = ev.assess(bad, exp, {"GCN-CHRONOLOGY"})
    failed = {c["name"] for c in checks if not c["passed"]}
    assert "no_foreign_module_rules" in failed

    # Null/missing check status must fail.
    nullish = dict(result, check_status={"coverage": {"status": "not_run"}})
    checks = ev.assess(nullish, exp, {"GCN-CHRONOLOGY"})
    failed = {c["name"] for c in checks if not c["passed"]}
    assert any(n.startswith("check_status:") for n in failed)

    # No manifest entry must fail.
    checks = ev.assess(result, None, {"GCN-CHRONOLOGY"})
    assert any(c["name"] == "expectation_declared" and not c["passed"]
               for c in checks)


@pytest.mark.parametrize("pack", ["gcn", "reptile", "fish"])
def test_evaluator_subset_passes(pack, tmp_path):
    """Run the real evaluator on a few packs across all variants; every
    case must satisfy its manifest expectations and the process must
    exit 0."""
    out = tmp_path / "eval-out"
    proc = subprocess.run(
        [sys.executable, str(EVAL), "--packs", pack,
         "--output", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=1800)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    files = list(out.glob("module-eval-*.json"))
    assert files, "evaluator wrote no JSON"
    data = json.loads(files[0].read_text())
    for r in data["results"]:
        assert r["expectations_passed"], \
            f"{r['case_id']}: {r['unexpected_errors']}"
