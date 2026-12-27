# FieldProof Agent Reliability Lab

The Reliability Lab is local-only. It validates provider retry policy, the
per-audit provider circuit breaker, failure visibility and safe degradation.
It does not need a Gemini key when run with `OfflineModel`; injected faults
replace selected calls while all other workflow stages use the scripted model.

## Policy

| Failure | Retry | Circuit | Expected outcome |
|---|---|---|---|
| Short-window 429 / per-minute rate limit | Bounded, honours Retry-After | Opens only after consecutive transient threshold | Retry and recover when provider responds |
| HTTP 500/502/503/504 | Bounded, honours Retry-After | Opens after consecutive transient threshold | Retry; stop further calls if threshold reached |
| Timeout | Bounded | Opens after consecutive transient threshold | Timeout is recorded; retry within configured limit |
| Daily/project quota exhausted | No | Immediate open | Stop new model calls for this run |
| Billing/account disabled | No | Immediate open | Stop new model calls for this run |
| Authentication/permission error | No | Immediate open | Stop new model calls for this run |
| Invalid structured output | No | Does not open | Affected agent fails; other eligible agents may continue |
| Unknown non-retryable error | No | Does not open | Affected agent fails and is visible in run record |

The circuit is scoped to one audit. Once open, it remains open for that run;
a new audit is required after the provider issue is fixed. Already-dispatched
parallel requests may finish, but the workflow rechecks the circuit immediately
before dispatching any waiting provider request. Deterministic checks do not use
the provider and continue to run after the circuit opens.

## Safe degradation

- Failed intake yields no extracted claims and marks intake incomplete; this is
  not treated as a clean project.
- Failed claim assessment produces `cannot_assess`, not `supported`.
- Failed adversarial review marks the affected claim for human review; it is not
  treated as an accepted challenge review.
- Failed remediation planning produces explicit `expert_review` fallback
  actions with status `proposed`.
- Tool failures, unexpected `stage_failed` / `workflow_failed` events and
  incomplete stages contribute to the run's degraded status.
- An execution marked partial cannot be approved as a complete assessment.
- Reports label partial execution and warn that missing AI assessments must not
  be treated as passed or supported.

## Run the deterministic local scenarios

From the repository root with dependencies installed:

```bash
python scripts/agent_failure_lab.py --scenario rate_limit_recovery
python scripts/agent_failure_lab.py --scenario service_unavailable_recovery
python scripts/agent_failure_lab.py --scenario timeout_recovery
python scripts/agent_failure_lab.py --scenario malformed_output
python scripts/agent_failure_lab.py --scenario daily_quota_exhausted
python scripts/agent_failure_lab.py --scenario billing_failure
python scripts/agent_failure_lab.py --scenario authentication_failure
python scripts/agent_failure_lab.py --scenario repeated_transient_circuit_open
```

To save machine-readable evidence:

```bash
python scripts/agent_failure_lab.py \
  --scenario daily_quota_exhausted \
  --output evaluation/reliability/daily_quota.json
```

By default, the script creates a temporary synthetic project and temporary
SQLite/output directories, then removes them. Use `--keep-data` only when you
need to inspect the generated run in the local database. It never modifies the
normal project folder and the fault injector is not exposed through the HTTP API.

## Tests

```bash
python -m pytest tests/test_agent_reliability.py tests/test_execution_api.py -q
```

The tests cover classification, retry recovery, timeouts, malformed output,
terminal quota handling, circuit threshold behaviour, deterministic checks
continuing while the provider circuit is open, tool-failure telemetry and
approval refusal for degraded runs.

## Interpretation limits

Offline fault injection proves the application's software response to known
failure conditions. It does not prove provider availability, Gemini model
quality, ecological accuracy or production-scale throughput. Those require
separate live-provider and professional validation. A retry that later succeeds
is recorded but does not degrade the run; an unrecovered failure does.
