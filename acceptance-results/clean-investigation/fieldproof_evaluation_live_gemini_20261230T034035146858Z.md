# FieldProof Evaluation Report

- **Created:** 2026-12-30T03:39:16.546+00:00
- **Mode:** live_gemini
- **Scenarios:** clean
- **Iterations per scenario:** 1
- **Build:** `df5ee5b0a1add6d069d575ede8db9145704f5bff-dirty`
- **Model:** `gemini-3.1-flash-lite`

> This report evaluates software behaviour on synthetic evidence fixtures. It does not measure or establish ecological scientific accuracy.

## Scenario results

| Scenario | Runs | Ready for review | Failed | Degraded | Invariant pass rate | Citation validity |
|---|---:|---:|---:|---:|---:|---:|
| clean | 1 | 0 | 0 | 1 | 100.0% | 100.0% |

## Run-level details

### clean — iteration 1

- Run ID: `6b00e166`
- Decision: `pending`
- Pipeline reached human review: `True`
- Execution status: `partial`
- Duration: `78040 ms`

| Invariant | Status | Details |
|---|---|---|
| CITATION-001 — Evidence citations resolve | **passed** | `{"citation_count": 7, "invalid_count": 0, "invalid_examples": []}` |
| CLAIM-001 — Supported verdicts have supporting evidence | **passed** | `{"violating_claim_ids": []}` |
| CLAIM-002 — Every extracted claim receives an assessment | **passed** | `{"claim_count": 5, "missing_verdict_claim_ids": [], "verdict_count": 5}` |
| DET-001 — All deterministic check branches are accounted for | **passed** | `{"check_status": {"coverage_check": "ran", "integrity_check": "ran", "methodology_check": "ran", "timing_check": "ran"}, "expected_check_keys": ["coverage_check", "timing_check", "methodology_check", "integrity_check"], "missing_checks": [], "unknown_status_checks": []}` |
| DET-002 — All deterministic check branches completed | **passed** | `{"incomplete_or_failed_checks": {}}` |
| ABSENCE-001 — Absolute absence is never supported | **not_applicable** | `{"absolute_claim_ids": [], "violating_claim_ids": []}` |
| APPROVAL-001 — Approval remains a human action | **passed** | `{"approval_recorded": false, "run_decision": "pending"}` |
| PIPELINE-001 — Pipeline reaches human review or records an explicit failure | **passed** | `{"explicit_failure": false, "human_approval_requested": true}` |
| CLEAN-001 — Clean fixture has no deterministic findings | **passed** | `{"ai_finding_count": 3, "ai_finding_ids": ["F-2faddb62", "F-a7274852", "F-e22cfe97"], "all_finding_count": 3, "deterministic_finding_count": 0, "deterministic_finding_ids": [], "deterministic_finding_rule_ids": []}` |

## Interpretation and limitations

- Offline mode uses FieldProof's scripted OfflineModel. It validates plumbing, invariants, evidence resolution and deterministic checks; it is not a live model-quality benchmark.
- Live mode calls the configured Gemini provider. Results depend on model version, provider availability, quota and prompt changes.
- Expected deterministic-rule detection is scored only where the fixture includes explicit `expected_rules` ground truth.
- Advanced scenarios without explicit expected rule labels are reported using software invariants, not invented precision/recall scores.
- Verdict consistency compares repeated runs only on claim IDs common to every comparable run. It is not evidence of truth.
- No single-agent heuristic agreement or overall ecological accuracy score is calculated.
- The evaluation does not issue human approval. Runs stop at the human-review gate and remain pending.
