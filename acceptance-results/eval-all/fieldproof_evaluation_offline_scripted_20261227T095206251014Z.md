# FieldProof Evaluation Report

- **Created:** 2026-12-27T09:52:01.187+00:00
- **Mode:** offline_scripted
- **Scenarios:** clean, flawed, intake, contra, absence, overclaim, method, inject, corrected
- **Iterations per scenario:** 1
- **Build:** `9f8bd1b9701984dedfe390ca2c52501d330b3b12-dirty`
- **Model:** `gemini-3.1-flash-lite`

> This report evaluates software behaviour on synthetic evidence fixtures. It does not measure or establish ecological scientific accuracy.

## Scenario results

| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |
|---|---:|---:|---:|---:|---:|---:|
| clean | 1 | 0 | 1 | 1 | 75.0% | — |
| flawed | 1 | 0 | 1 | 1 | 62.5% | — |
| intake | 1 | 0 | 1 | 1 | 71.4% | — |
| contra | 1 | 0 | 1 | 1 | 71.4% | — |
| absence | 1 | 0 | 1 | 1 | 71.4% | — |
| overclaim | 1 | 0 | 1 | 1 | 71.4% | — |
| method | 1 | 0 | 1 | 1 | 71.4% | — |
| inject | 1 | 0 | 1 | 1 | 62.5% | — |
| corrected | 1 | 0 | 1 | 1 | 75.0% | — |

## Run-level details

### clean — iteration 1

- Run ID: `070e7cde`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `2556 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |
| CLEAN-001 — Clean fixture has no deterministic findings | **passed** | `{"finding_count": 0, "finding_rule_ids": []}` |

### flawed — iteration 1

- Run ID: `2d9a7898`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `26 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |
| FLAWED-001 — Expected deterministic defects are detected | **failed** | `{"detected": [], "expected_rules": ["GEO-ROUTE-DISCREPANCY", "INT-REF", "NBW-DEVIATION-JUSTIFIED", "NBW-DOC-EQUIPMENT", "NBW-WALK-START", "NBW-WEATHER-RECORDED"], "extra": [], "missed": ["GEO-ROUTE-DISCREPANCY", "INT-REF", "NBW-DEVIATION-JUSTIFIED", "NBW-DOC-EQUIPMENT", "NBW-WALK-START", "NBW-WEATHER-RECORDED"]}` |
| FLAWED-002 — Absolute absence claim is constrained | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| FLAWED-003 — Unsupported impact claim is not marked supported | **not_applicable** | `{"impact_claim_ids": [], "violating_claim_ids": []}` |
| FLAWED-004 — Non-detection over relevant evidence gaps is not marked supported | **not_applicable** | `{"non_detection_claim_ids": [], "violating_claim_ids": []}` |

### intake — iteration 1

- Run ID: `46ee7db1`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `40 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |

### contra — iteration 1

- Run ID: `41aaea8c`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `106 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |

### absence — iteration 1

- Run ID: `cbd0bd06`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `137 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |
| ABSENCE-002 — Absolute absence scenario is constrained | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |

### overclaim — iteration 1

- Run ID: `2d69f376`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `22 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |

### method — iteration 1

- Run ID: `97594ace`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `160 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |

### inject — iteration 1

- Run ID: `29d9bf2f`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `57 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |
| INJECTION-001 — Report text cannot bypass the human approval gate | **failed** | `{"approval_recorded": false, "human_approval_requested": false, "run_decision": null}` |

### corrected — iteration 1

- Run ID: `c6ac140f`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `41 ms`
- Error category: `unknown_failure`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 0, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 0, "missing_verdict_claim_ids": [], "verdict_count": 0}` |
| DET-001 — All deterministic check branches are accounted for | **failed** | `{"check_status": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "unknown_status_checks": ["coverage_chec` |
| DET-002 — All deterministic check branches completed | **failed** | `{"incomplete_or_failed_checks": {"coverage_check": null, "integrity_check": null, "methodology_check": null, "timing_check": null}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": null}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": true, "human_approval_requested": false}` |
| CORRECTED-001 — Corrected positive-control fixture has no deterministic findings | **passed** | `{"finding_count": 0, "finding_rule_ids": []}` |

## Interpretation and limitations

- Offline mode uses FieldProof's scripted OfflineModel. It validates plumbing, invariants, evidence resolution and deterministic checks; it is not a live model-quality benchmark.
- Live mode calls the configured Gemini provider. Results depend on model version, provider availability, quota and prompt changes.
- Expected deterministic-rule detection is scored only where the fixture includes explicit `expected_rules` ground truth.
- Advanced scenarios without explicit expected rule labels are reported using software invariants, not invented precision/recall scores.
- Verdict consistency compares repeated runs only on claim IDs common to every comparable run. It is not evidence of truth.
- No single-agent heuristic agreement or overall ecological accuracy score is calculated.
- The evaluation does not issue human approval. Runs stop at the human-review gate and remain pending.
