# FieldProof Evaluation Report

- **Created:** 2026-12-27T09:55:22.392+00:00
- **Mode:** offline_scripted
- **Scenarios:** clean, flawed, absence
- **Iterations per scenario:** 2
- **Build:** `9f8bd1b9701984dedfe390ca2c52501d330b3b12-dirty`
- **Model:** `gemini-3.1-flash-lite`

> This report evaluates software behaviour on synthetic evidence fixtures. It does not measure or establish ecological scientific accuracy.

## Scenario results

| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |
|---|---:|---:|---:|---:|---:|---:|
| clean | 2 | 2 | 0 | 0 | 100.0% | 100.0% |
| flawed | 2 | 2 | 0 | 0 | 100.0% | 100.0% |
| absence | 2 | 2 | 0 | 0 | 100.0% | 100.0% |

## Run-level details

### clean — iteration 1

- Run ID: `edd3357c`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `2494 ms`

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

### clean — iteration 2

- Run ID: `a5ea826e`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1202 ms`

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

- Run ID: `e0d13b3f`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1223 ms`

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

### flawed — iteration 2

- Run ID: `81b8dfb9`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `1051 ms`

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

### absence — iteration 1

- Run ID: `7bb9af2e`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `554 ms`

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

### absence — iteration 2

- Run ID: `846eb215`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `in_progress`
- Duration: `688 ms`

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

## Interpretation and limitations

- Offline mode uses FieldProof's scripted OfflineModel. It validates plumbing, invariants, evidence resolution and deterministic checks; it is not a live model-quality benchmark.
- Live mode calls the configured Gemini provider. Results depend on model version, provider availability, quota and prompt changes.
- Expected deterministic-rule detection is scored only where the fixture includes explicit `expected_rules` ground truth.
- Advanced scenarios without explicit expected rule labels are reported using software invariants, not invented precision/recall scores.
- Verdict consistency compares repeated runs only on claim IDs common to every comparable run. It is not evidence of truth.
- No single-agent heuristic agreement or overall ecological accuracy score is calculated.
- The evaluation does not issue human approval. Runs stop at the human-review gate and remain pending.
