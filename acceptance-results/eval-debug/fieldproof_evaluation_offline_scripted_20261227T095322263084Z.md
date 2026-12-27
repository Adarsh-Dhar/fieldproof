# FieldProof Evaluation Report

- **Created:** 2026-12-27T09:53:20.813+00:00
- **Mode:** offline_scripted
- **Scenarios:** clean
- **Iterations per scenario:** 1
- **Build:** `9f8bd1b9701984dedfe390ca2c52501d330b3b12-dirty`
- **Model:** `gemini-3.1-flash-lite`

> This report evaluates software behaviour on synthetic evidence fixtures. It does not measure or establish ecological scientific accuracy.

## Scenario results

| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |
|---|---:|---:|---:|---:|---:|---:|
| clean | 1 | 0 | 1 | 1 | 75.0% | — |

## Run-level details

### clean — iteration 1

- Run ID: `0ed0b92a`
- Decision: `None`
- Pipeline reached human review: `False`
- Execution status: `partial`
- Duration: `827 ms`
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

## Interpretation and limitations

- Offline mode uses FieldProof's scripted OfflineModel. It validates plumbing, invariants, evidence resolution and deterministic checks; it is not a live model-quality benchmark.
- Live mode calls the configured Gemini provider. Results depend on model version, provider availability, quota and prompt changes.
- Expected deterministic-rule detection is scored only where the fixture includes explicit `expected_rules` ground truth.
- Advanced scenarios without explicit expected rule labels are reported using software invariants, not invented precision/recall scores.
- Verdict consistency compares repeated runs only on claim IDs common to every comparable run. It is not evidence of truth.
- No single-agent heuristic agreement or overall ecological accuracy score is calculated.
- The evaluation does not issue human approval. Runs stop at the human-review gate and remain pending.
