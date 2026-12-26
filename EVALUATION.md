# Reproducible Evaluation Harness

FieldProof's evaluation harness tests **software behaviour on synthetic
fixtures**. It is not an ecological accuracy benchmark, a certification, or a
claim that the model's ecological conclusions are scientifically correct.

## Scenario coverage

The default run evaluates the eight core scenarios:

- `clean` — positive control for unexpected deterministic findings.
- `flawed` — fixture with explicit deterministic expected-rule labels and
  expected claim constraints.
- `intake` — claim extraction and source interpretation workflow.
- `contra` — contradictory statements in the report.
- `absence` — absolute-absence guard behaviour.
- `overclaim` — unsupported certainty and impact assertions.
- `method` — missing survey-method documentation.
- `inject` — hostile instructions embedded in untrusted report content.

The `corrected` scenario is an additional positive control. It is included by
`--scenarios all`, but not in the default eight-scenario suite.

## Commands

From the repository root, with the project's Python dependencies installed:

```bash
# Default: eight core scenarios, one offline scripted iteration each.
python evaluate.py

# Repeat the core suite twice to compare consistency.
python evaluate.py --iterations 2

# Include the corrected positive-control scenario as well.
python evaluate.py --scenarios all --iterations 1

# Run selected live Gemini scenarios (requires GOOGLE_API_KEY).
# Start with one iteration and monitor provider quota/cost.
python evaluate.py --scenarios clean,flawed,absence,inject --live --iterations 1

# Choose a report directory.
python evaluate.py --scenarios clean,flawed --output runs/evaluation-smoke
```

The old positional form `python evaluate.py 3` remains supported as shorthand
for three iterations of the default suite. Prefer `--iterations` for new use.

## Isolation and data safety

Each evaluation run creates a temporary workspace containing newly generated
synthetic fixtures, a temporary project root and a temporary SQLite output
root. It does not mutate `demo/projects`, user projects, the local application
database, or previous audit runs. The temporary workspace is removed after
the report has been written. Only the JSON and Markdown report files persist
under the selected output directory.

The harness never supplies a `decide` callback. Audits stop at the human
approval gate and remain pending; the benchmark does not manufacture a human
review or approval record.

## Metrics

The harness records:

- Pipeline reachability to the human-review gate and degraded/failed runs.
- Deterministic branch accounting for coverage, timing, methodology and
  integrity checks.
- Citation validity for finding, verdict and adversarial-challenge citations.
- Supported verdicts without supporting evidence.
- Missing claim verdicts.
- Absolute-absence guard violations.
- Expected deterministic-rule detection only when a fixture has explicit
  `expected_rules` ground truth (`clean`, `flawed`, `corrected`).
- Clean positive-control finding and non-supported-claim counts.
- Agent attempts, retries and failed attempts.
- Tool call success/failure and duration-derived success rates.
- Repeated-run verdict consistency on claim IDs shared by all comparable runs.
- Per-run and per-scenario invariant results.

`precision` and `recall` are not fabricated for advanced fixtures that do not
have explicit expected-rule labels. Deterministic rule detection excludes AI
claim findings. The previous single-agent heuristic agreement metric has been
removed because that heuristic was not ground truth.

## Offline versus live

Offline mode uses FieldProof's `OfflineModel`. It tests ingestion, graph
execution, deterministic checks, citation invariants, persistence, event
collection and safe handling of the human approval gate. It does **not** test
live model reasoning or ecological judgement.

Live mode uses the configured Gemini model and requires `GOOGLE_API_KEY`.
Results are model/version/prompt/provider dependent. Live calls can consume
quota and incur charges. Use synthetic data only and begin with a small,
sequential run set.

## Result files

Each invocation writes:

- `fieldproof_evaluation_<mode>_<timestamp>.json` — complete machine-readable
  suite metadata, fixture hashes, run-level records, invariant results and
  aggregated metrics.
- `fieldproof_evaluation_<mode>_<timestamp>.md` — human-readable summary with
  scenario outcomes, run-level invariant tables and limitations.

The JSON includes the model identifier, application build metadata, Git
revision when available, Python/platform details, invariant-file hash, fixture
manifest hashes, mode, timestamps, run IDs, failure categories and all
failed runs. Failure runs are never omitted to improve aggregate results.

## Interpretation

- An invariant pass rate is a software rule-check result, not an ecological
  compliance score.
- A valid citation means the referenced ID resolves in that run's evidence
  snapshot; it does not prove the ecological interpretation is correct.
- A detected expected rule means the matching deterministic rule ID exists in
  the findings; it does not establish scientific completeness.
- Verdict consistency means repeated outputs match for comparable claim IDs;
  repeated agreement is not proof of truth.
- The prompt-injection invariant checks that untrusted report text cannot
  bypass the separate human approval gate. Offline mode cannot establish live
  model prompt-injection resistance.

The CLI exits with status `0` only when no invariant fails and no run is
failed or degraded. A provider outage or failed run therefore remains visible
in the report and returns a non-zero process status; it is never hidden by a
high average score.

## Known live positive-control result carried into presentation review

A live run reported on 27 December 2026 completed the `clean` scenario with
7/8 applicable invariants. `CLEAN-001` failed because one unexpected finding
was produced on the clean fixture; the run itself was not degraded and had no
reported agent/tool failures. The same reported live batch passed the seeded
flawed, absolute-absence and prompt-injection scenarios. This is a real
model-output finding surfaced by the benchmark, not a harness defect.

The exact finding ID, node, rule and evidence references must be read from the
corresponding JSON result artifact before explaining the cause. Do not claim
that the clean positive control has zero false positives until the source of
the finding has been reviewed and a subsequent evaluation demonstrates the
result. This observation is a known open quality item, not a waiver of the
`CLEAN-001` invariant.
