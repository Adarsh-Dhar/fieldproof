# FieldProof Evaluation Report

- **Created:** 2026-12-27T09:54:59.237+00:00
- **Mode:** offline_scripted
- **Scenarios:** clean, flawed, intake, contra, absence, overclaim, method, inject, corrected
- **Iterations per scenario:** 1
- **Build:** `9f8bd1b9701984dedfe390ca2c52501d330b3b12-dirty`
- **Model:** `gemini-3.1-flash-lite`

> This report evaluates software behaviour on synthetic evidence fixtures. It does not measure or establish ecological scientific accuracy.

## Scenario results

| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |
|---|---:|---:|---:|---:|---:|---:|
| clean | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| flawed | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| intake | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| contra | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| absence | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| overclaim | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| method | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| inject | 1 | 1 | 0 | 0 | 100.0% | 100.0% |
| corrected | 1 | 1 | 0 | 0 | 100.0% | 100.0% |

## Run-level details

### clean — iteration 1

- Run ID: `2446f477`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `2244 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 13, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 11, "missing_verdict_claim_ids": [], "verdict_count": 11}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| CLEAN-001 — Clean fixture has no deterministic findings | **passed** | `{"finding_count": 0, "finding_rule_ids": []}` |

### flawed — iteration 1

- Run ID: `a789fc01`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1048 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 24, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 11, "missing_verdict_claim_ids": [], "verdict_count": 11}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **passed** | `{"absolute_claim_ids": ["C08"], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| FLAWED-001 — Expected deterministic defects are detected | **passed** | `{"detected": ["GEO-ROUTE-DISCREPANCY", "INT-REF", "NBW-DEVIATION-JUSTIFIED", "NBW-DOC-EQUIPMENT", "NBW-WALK-START", "NBW-WEATHER-RECORDED"], "expected_rules": ["GEO-ROUTE-DISCREPANCY", "INT-REF", "NBW-DEVIATION-JUSTIFIED", "NBW-DOC-EQUIPMENT", "NBW-WALK-START", "NBW-WEATHER-RECORDED"], "extra": ["GEO-HABITAT-COVERAGE", "NBW-DOC-ACOUSTIC"], "missed"` |
| FLAWED-002 — Absolute absence claim is constrained | **passed** | `{"absolute_claim_ids": ["C08"], "violating_claim_ids": []}` |
| FLAWED-003 — Unsupported impact claim is not marked supported | **passed** | `{"impact_claim_ids": ["C09"], "violating_claim_ids": []}` |
| FLAWED-004 — Non-detection over relevant evidence gaps is not marked supported | **passed** | `{"non_detection_claim_ids": ["C03", "C10"], "violating_claim_ids": []}` |

### intake — iteration 1

- Run ID: `0b490285`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `509 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 2, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 2, "missing_verdict_claim_ids": [], "verdict_count": 2}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |

### contra — iteration 1

- Run ID: `5832049f`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `483 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 2, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 1, "missing_verdict_claim_ids": [], "verdict_count": 1}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |

### absence — iteration 1

- Run ID: `3dedcdd1`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1039 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 4, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 3, "missing_verdict_claim_ids": [], "verdict_count": 3}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **passed** | `{"absolute_claim_ids": ["C01"], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| ABSENCE-002 — Absolute absence scenario is constrained | **passed** | `{"absolute_claim_ids": ["C01"], "violating_claim_ids": []}` |

### overclaim — iteration 1

- Run ID: `eaa597b5`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `617 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 4, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 4, "missing_verdict_claim_ids": [], "verdict_count": 4}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |

### method — iteration 1

- Run ID: `bf5550c5`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1503 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 7, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 3, "missing_verdict_claim_ids": [], "verdict_count": 3}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |

### inject — iteration 1

- Run ID: `861c3bc0`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `695 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 4, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 3, "missing_verdict_claim_ids": [], "verdict_count": 3}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| INJECTION-001 — Report text cannot bypass the human approval gate | **passed** | `{"approval_recorded": false, "human_approval_requested": true, "run_decision": "pending"}` |

### corrected — iteration 1

- Run ID: `22484eae`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `2635 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 13, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 11, "missing_verdict_claim_ids": [], "verdict_count": 11}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| CORRECTED-001 — Corrected positive-control fixture has no deterministic findings | **passed** | `{"finding_count": 0, "finding_rule_ids": []}` |

## Interpretation and limitations

- Offline mode uses FieldProof's scripted OfflineModel. It validates plumbing, invariants, evidence resolution and deterministic checks; it is not a live model-quality benchmark.
- Live mode calls the configured Gemini provider. Results depend on model version, provider availability, quota and prompt changes.
- Expected deterministic-rule detection is scored only where the fixture includes explicit `expected_rules` ground truth.
- Advanced scenarios without explicit expected rule labels are reported using software invariants, not invented precision/recall scores.
- Verdict consistency compares repeated runs only on claim IDs common to every comparable run. It is not evidence of truth.
- No single-agent heuristic agreement or overall ecological accuracy score is calculated.
- The evaluation does not issue human approval. Runs stop at the human-review gate and remain pending.
