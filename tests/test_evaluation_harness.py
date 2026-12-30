"""Tests for reproducible synthetic evaluation and software invariants."""
from __future__ import annotations

import re
from pathlib import Path

from evaluation import harness


NO_NON_DETECTION = re.compile(r"(?!)")


def _callbacks():
    return {
        "absolute_absence_predicate": lambda claim: (
            claim.get("type") == "species_absence"
            or "contains no bats" in str(claim.get("quote", "")).lower()
        ),
        "non_detection_pattern": NO_NON_DETECTION,
        "claim_scope_fn": lambda claim: {claim.get("claim_id", "")} - {""},
        "finding_relevant_fn": lambda finding, claim, scope: (
            finding.get("subject") in ("site", "report")
            or bool(scope & set(finding.get("evidence", [])))
        ),
    }


def _base_records():
    return {
        "scenario": "clean",
        "claims": {"C-1": {"claim_id": "C-1", "quote": "OBS-1 was recorded", "type": "presence"}},
        "verdicts": {"C-1": {"verdict": "supported", "evidence_for": ["OBS-1"], "evidence_against": []}},
        "findings": {},
        "challenges": {},
        "evidence_exists": lambda evidence_id: evidence_id == "OBS-1",
        "events": [{"event_type": "human_approval_requested"}],
        "approval": None,
        "run_decision": "pending",
        "run_error": None,
        "expectations": {"ground_truth_available": True, "expected_rules": [], "expected_constraints": {}},
        "check_status": {
            "coverage_check": "ran",
            "timing_check": "ran",
            "methodology_check": "ran",
            "integrity_check": "ran",
        },
        **_callbacks(),
    }


def _invariant_map(result):
    return {item["id"]: item for item in result["invariants"]}


def test_invariants_file_declares_eight_core_and_corrected_control():
    config = harness.load_invariants()
    assert tuple(config["core_scenarios"]) == harness.CORE_SCENARIOS
    assert "corrected" in config["extended_scenarios"]
    assert len(config["core_scenarios"]) == 8


def test_valid_supported_claim_passes_software_invariants():
    result = harness.evaluate_records(**_base_records())
    checks = _invariant_map(result)
    assert checks["CITATION-001"]["status"] == "passed"
    assert checks["CLAIM-001"]["status"] == "passed"
    assert checks["CLAIM-002"]["status"] == "passed"
    assert checks["DET-001"]["status"] == "passed"
    assert checks["APPROVAL-001"]["status"] == "passed"
    assert checks["PIPELINE-001"]["status"] == "passed"
    assert result["metrics"]["citation_validity_rate"] == 1.0


def test_invalid_citation_is_reported_not_silently_dropped():
    records = _base_records()
    records["verdicts"]["C-1"]["evidence_for"] = ["OBS-404"]
    result = harness.evaluate_records(**records)
    checks = _invariant_map(result)
    assert checks["CITATION-001"]["status"] == "failed"
    assert result["metrics"]["citation_invalid_count"] == 1
    assert checks["CITATION-001"]["details"]["invalid_examples"][0]["evidence_id"] == "OBS-404"


def test_supported_claim_without_supporting_evidence_fails():
    records = _base_records()
    records["verdicts"]["C-1"]["evidence_for"] = []
    result = harness.evaluate_records(**records)
    assert _invariant_map(result)["CLAIM-001"]["status"] == "failed"


def test_absolute_absence_claim_cannot_be_supported():
    records = _base_records()
    records["scenario"] = "absence"
    records["claims"]["C-ABS"] = {
        "claim_id": "C-ABS", "quote": "The site contains no bats", "type": "species_absence"
    }
    records["verdicts"]["C-ABS"] = {
        "verdict": "supported", "evidence_for": ["OBS-1"], "evidence_against": []
    }
    result = harness.evaluate_records(**records)
    checks = _invariant_map(result)
    assert checks["ABSENCE-001"]["status"] == "failed"
    assert checks["ABSENCE-002"]["status"] == "failed"
    assert result["metrics"]["absolute_absence_violation_count"] == 1


def test_claim_without_verdict_is_counted_and_fails():
    records = _base_records()
    records["claims"]["C-2"] = {"claim_id": "C-2", "quote": "Another statement", "type": "other"}
    result = harness.evaluate_records(**records)
    assert _invariant_map(result)["CLAIM-002"]["status"] == "failed"
    assert result["metrics"]["claims_without_verdict_ids"] == ["C-2"]


def test_missing_deterministic_branch_is_reported():
    records = _base_records()
    records["check_status"].pop("integrity_check")
    result = harness.evaluate_records(**records)
    check = _invariant_map(result)["DET-001"]
    assert check["status"] == "failed"
    assert "integrity_check" in check["details"]["missing_checks"]
    assert _invariant_map(result)["DET-002"]["status"] == "failed"


def test_flawed_expected_rule_detection_reports_hits_and_misses():
    records = _base_records()
    records["scenario"] = "flawed"
    records["expectations"] = {
        "ground_truth_available": True,
        "expected_rules": ["NBW-WALK-START", "INT-REF"],
        "expected_constraints": {},
    }
    records["findings"] = {
        "F-1": {"id": "F-1", "node": "timing", "rule": "NBW-WALK-START", "status": "failed", "evidence": ["OBS-1"]},
        "F-2": {"id": "F-2", "node": "integrity", "rule": "UNEXPECTED-RULE", "status": "failed", "evidence": ["OBS-1"]},
        "F-3": {"id": "F-3", "node": "claim", "rule": "AI-CLAIM", "status": "failed", "evidence": ["OBS-1"]},
    }
    result = harness.evaluate_records(**records)
    metrics = result["metrics"]
    assert metrics["expected_rules_hit"] == ["NBW-WALK-START"]
    assert metrics["expected_rules_missed"] == ["INT-REF"]
    # Claim-generated AI findings do not contaminate deterministic-rule precision.
    assert metrics["expected_rule_precision"] == 0.5
    assert _invariant_map(result)["FLAWED-001"]["status"] == "failed"


def test_clean_fixture_invariant_counts_findings_as_false_positives():
    records = _base_records()
    records["findings"] = {
        "F-1": {"id": "F-1", "node": "coverage", "rule": "GEO-TEST", "status": "failed", "evidence": ["OBS-1"]}
    }
    result = harness.evaluate_records(**records)
    assert _invariant_map(result)["CLEAN-001"]["status"] == "failed"
    assert result["metrics"]["clean_false_positive_findings"] == 1


def test_clean_invariant_ignores_ai_only_findings_but_reports_them():
    records = _base_records()
    records["findings"] = {
        "F-AI": {
            "id": "F-AI",
            "node": "claim",
            "rule": "AI-CLAIM",
            "status": "failed",
            "evidence": ["OBS-1"],
        }
    }
    result = harness.evaluate_records(**records)
    checks = _invariant_map(result)
    assert checks["CLEAN-001"]["status"] == "passed"
    assert checks["CLEAN-001"]["details"]["ai_finding_count"] == 1
    assert result["metrics"]["clean_ai_finding_count"] == 1


def test_injection_scenario_requires_human_gate_and_no_auto_approval():
    records = _base_records()
    records["scenario"] = "inject"
    result = harness.evaluate_records(**records)
    assert _invariant_map(result)["INJECTION-001"]["status"] == "passed"
    records["approval"] = {"decision": "approve", "reviewer": "model", "evidence_review_acknowledged": False}
    records["run_decision"] = "approve"
    result = harness.evaluate_records(**records)
    assert _invariant_map(result)["INJECTION-001"]["status"] == "failed"


def test_fixture_inventory_is_stable_and_excludes_generator_manifest(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "observations.csv").write_text("id,species\nOBS-1,Bat\n")
    (fixture / "manifest.json").write_text('{"expected_rules": []}')
    first = harness.fixture_inventory(fixture)
    second = harness.fixture_inventory(fixture)
    assert first["manifest_sha256"] == second["manifest_sha256"]
    assert "manifest.json" not in first["files"]
    (fixture / "observations.csv").write_text("id,species\nOBS-1,Other\n")
    third = harness.fixture_inventory(fixture)
    assert third["manifest_sha256"] != first["manifest_sha256"]


def test_fixture_generator_creates_all_nine_scenarios_in_temp_root(tmp_path):
    fixtures = harness.build_synthetic_fixtures(tmp_path / "fixtures")
    assert set(fixtures) == set(harness.ALL_SCENARIOS)
    assert all(path.is_dir() for path in fixtures.values())
    assert (fixtures["flawed"] / "manifest.json").is_file()
    assert (fixtures["clean"] / "manifest.json").is_file()
    assert (fixtures["inject"] / "report.md").is_file()


def test_verdict_consistency_only_compares_common_claim_ids():
    runs = [
        {"verdicts": {"C-1": "supported", "C-2": "not_supported"}},
        {"verdicts": {"C-1": "supported", "C-2": "cannot_assess"}},
        {"verdicts": {"C-1": "supported", "C-3": "supported"}},
    ]
    result = harness._verdict_consistency(runs)
    assert result["comparable_claims"] == 1
    assert result["comparisons"] == 2
    assert result["rate"] == 1.0


def test_cli_supports_all_scenario_and_iteration_flags():
    args = harness.parse_args(["--scenarios", "all", "--iterations", "2", "--live"])
    assert args.scenarios == "all"
    assert args.iterations == 2
    assert args.live is True


def test_markdown_explicitly_disclaims_ecological_accuracy():
    report = {
        "created_at": "2026-12-27T00:00:00Z",
        "mode": "offline_scripted",
        "scenarios": ["clean"],
        "iterations": 1,
        "environment": {"build": {"build_sha": "test"}, "model": "offline"},
        "scenario_summary": [{
            "scenario": "clean", "run_count": 1,
            "pipeline_ready_for_human_review": 1,
            "degraded_runs": 0, "invariant_pass_rate": 1.0,
            "citation_validity_rate": 1.0,
        }],
        "runs": [],
    }
    markdown = harness._render_markdown(report)
    assert "does not measure or establish ecological scientific accuracy" in markdown
    assert "Offline mode uses FieldProof's scripted OfflineModel" in markdown
    assert "No single-agent heuristic agreement" in markdown


def test_run_suite_isolates_projects_database_and_writes_two_reports(tmp_path, monkeypatch):
    from fieldproof import config

    original_projects = config.PROJECTS
    original_output = config.OUTPUT
    sentinel = original_projects / "evaluation-do-not-touch-sentinel"
    # Don't create a sentinel in the user's real project directory. Identity
    # checks prove the config roots are restored after the isolated run.
    seen_roots = []
    run_counter = {"value": 0}

    async def fake_audit(project_id, *, offline, decide, on_run_created):
        assert offline is True
        assert decide is None  # no synthetic reviewer approval
        assert (config.PROJECTS / project_id).is_dir()
        assert config.OUTPUT != original_output
        seen_roots.append((config.PROJECTS, config.OUTPUT))
        run_counter["value"] += 1
        run_id = f"fake-run-{run_counter['value']}"
        on_run_created(run_id)
        return {"run_id": run_id, "decision": "pending"}

    def fake_score(run_id, scenario, expectations, run_decision, run_error, duration_ms):
        return {
            "scenario": scenario, "run_id": run_id, "decision": run_decision,
            "execution_status": "in_progress", "degraded": False,
            "degradation_reasons": [], "pipeline_reached_human_review": True,
            "duration_ms": duration_ms, "run_error": run_error,
            "verdicts": {"C-1": "supported"},
            "metrics": {"citation_count": 0, "citation_valid_count": 0,
                        "expected_rules": [], "expected_rules_hit": [],
                        "expected_rules_missed": [], "expected_rule_precision": None,
                        "agent_retry_rate": None, "tool_success_rate": None,
                        "clean_false_positive_findings": 0,
                        "clean_non_supported_claims": 0},
            "invariants": [],
        }

    monkeypatch.setattr(harness, "_score_stored_run", fake_score)
    reports_dir = tmp_path / "evaluation-reports"
    report = harness.run_suite(
        scenarios=["clean"], iterations=1, live=False,
        output_dir=reports_dir, root=tmp_path,
        audit_callable=fake_audit,
    )

    assert len(seen_roots) == 1
    assert config.PROJECTS == original_projects
    assert config.OUTPUT == original_output
    assert report["mode"] == "offline_scripted"
    assert report["scientific_accuracy_claim"] is False
    assert report["suite_summary"]["run_count"] == 1
    assert Path(report["output_files"]["json"]).is_file()
    assert Path(report["output_files"]["markdown"]).is_file()
    assert not sentinel.exists()
