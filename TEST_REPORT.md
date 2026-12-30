# FieldProof — Full Agent Test Report

## Survey-module hardening pass — 2026-12-31 (uncommitted working tree)

AI-only backlog implementation across the 11 non-NBW survey modules.
All results below were executed on the working tree. The per-module
evaluation (`scripts/evaluate_modules.py`) covered all 11 packs x 7
variants: **77/77 expectation assertions passed** (65 in the main run +
the 12 bird/reptile cases re-run after rulebook entries for the new
timing/playback rules were added; artefacts in
`acceptance-results/final-module-acceptance/` and
`acceptance-results/final-module-acceptance-rerun/`).

| Check | Command | Result |
|---|---|---|
| Python compile | `python -m compileall -q fieldproof tests` | PASS |
| Backend tests | `python -m pytest tests -q` (excl. eval-acceptance subset) | **726 passed** |
| Survey suite | `python -m pytest tests/surveys -q` | **123 passed** (incl. 23 new schema-extension tests) |
| Eval manifest + assess() unit tests | `pytest tests/surveys/test_evaluation_acceptance.py` | 5 passed (incl. real evaluator subsets for gcn/reptile/fish, exit 0) |
| Module evaluation | `scripts/evaluate_modules.py` (77 cases) | **77/77 expectations passed**, exit 0 |
| Rulebook provenance | `validate_rulebook` over all 12 modules | 0 problems — every `code_ref`/`test_ref` resolves |
| Threshold audit | `scripts/audit_thresholds.py` | No provisional-threshold hard failures |
| Source audit regen | `scripts/audit_rulebook_sources.py` | `docs/RULEBOOK_SOURCE_AUDIT.md` regenerated |
| Frontend tests | `npm test -- --run` | **196 passed** (29 files) |
| Frontend build | `npm run build` | PASS (chunk-size warning only) |
| Compose config | `docker compose config -q` | PASS |
| Docker build | `docker compose build` | PASS — `fieldproof-api` + `fieldproof-web` |
| Docker smoke | `docker compose up -d` + `/healthz`, `/readyz`, frontend | all OK |

What changed: trusted per-module rulebook summaries in agent prompts;
provisional thresholds (fish water temperature, reptile bedding)
demoted to review-required; eleven optional evidence schemas with typed
fields, link/chronology/numeric checks; versioned local taxonomy
snapshot; verifiable `code_ref`/`test_ref`; derived
`protocol_rules_encoded`; expectation-driven module evaluator with
non-zero exit on assertion failures.

## Release-candidate verification — v0.1.0-beta (2026-12-30)

All results below were **actually executed** on the release-candidate
working tree (see `release/VERSION`, `git log` for the commit). Nothing
in this section is projected or carried over from earlier runs. The
historical sections below (§1 onward, dated 2026-12-21) describe earlier
test campaigns and predate this commit; live-model results there are
historical evidence only.

| Check | Command | Result |
|---|---|---|
| Python compile | `python -m compileall -q fieldproof scripts evaluation tests` | PASS (no output) |
| Backend tests | `python -m pytest tests -q` | **624 passed**, 0 failed (552 s) |
| Frontend install | `cd frontend && npm ci` | PASS |
| Frontend tests | `npm test -- --run` | **196 passed** (29 files) |
| Frontend build | `npm run build` | PASS (`tsc -b && vite build`; chunk-size warning only) |
| Compose config | `docker compose config -q` | PASS |
| Docker build | `docker compose build` | PASS — `fieldproof-api` + `fieldproof-web` images built (first attempt failed at image export on a full Docker host disk; `docker builder prune` freed space and the rebuild succeeded) |
| Secret scan | `gitleaks git . --config .gitleaks.toml` | **no leaks found** (8 initial hits were GBIF public dataset-key UUIDs, allowlisted) |

Focused suites re-run after the final code change (backup reference-data
+ scheduler quarantine): `tests/test_backup_reference_data.py` (6),
`tests/test_backup_scheduler.py` (12), `tests/test_backup_offsite.py`
(9), `tests/test_evaluation_harness.py`, `tests/test_reference_readiness.py`,
`tests/reference_data/test_reference_licensing.py`,
`tests/test_biodiversity_privacy.py` — **71 passed**.

New coverage added in this pass:

- `store.backup_reference_data()` — reference SQLite DB via the backup
  API, source inventory, dataset manifests (`reports/`, `schemas/`),
  acquisition status and licence/attribution metadata; raw third-party
  payloads excluded; `reference_data_backup_manifest.json` written.
- `verify_backup.py` — quick_check + required-metadata checks for the
  `reference_data/` snapshot section; `restore.py` restores it.
- `backup_scheduler.read_state()` — malformed JSON / non-object state /
  unparseable `last_success_at` quarantined to `*.corrupt-<UTC>` and
  treated as "no valid state" (fresh verified backup runs); state I/O
  errors propagate as failures, never silent success.

Not executed (by design — no live credentials/side effects in CI or this
run): live Gemini audits, Auth0 round-trips, real S3 uploads, NBN/GBIF
live downloads. See `docs/EVALUATION.md` and `ops/DEPLOY.md` for the
manual procedures.

---

Date: 2026-12-21
Workspace: `/Users/adarsh/Documents/fieldproof-zyrelix`
Model under test: `gemini-3.1-flash-lite` (free tier, `GOOGLE_API_KEY` from `.env`)

> **Reading guide.** This report consolidates two runs: the original 27-test
> suite (§3, first block) and the post-repair 48-test suite (§3, second
> block). All live Gemini results in §5–§6 **predate the backend repair
> pass** described in §3 — they exercised the pre-repair code and should be
> treated as historical evidence of model behaviour, not of the current
> build. No live audits have been re-run since the repairs or the §7
> release-pass fixes. Section 7 documents the current code state.

## 1. Environment / configuration changes made during testing

| Item | Before | After |
|---|---|---|
| `FIELDPROOF_MODEL` (`.env`, `.env.example`) | `gemini-flash-latest` (returning 503) | `gemini-3.1-flash-lite` |
| `scripts/live_validate.py` `MODELS` | `gemini-2.5-flash`, `gemini-flash-latest`, `gemini-3.1-flash-lite` | `gemini-3.1-flash-lite`, `gemini-2.5-flash`, `gemini-3.5-flash-lite` |
| `/tmp/run_gemini_tests.py` `TEST_MODEL` fallback | `gemma-4-31b-it` | `gemini-3.1-flash-lite` |
| `demo/projects/` | only `flawed`, `clean` | + `intake`, `contra`, `absence`, `overclaim`, `method`, `inject` (new `demo/make_scenarios.py`) |

## 2. Model availability probe (curl → `generateContent`)

Requests sent to `https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent`
with body `{"contents":[{"parts":[{"text":"say ok"}]}]}`:

| Model | HTTP | Response |
|---|---|---|
| `gemma-4-31b-it` | 503 | "This model is currently experiencing high demand" |
| `gemini-3.5-flash-lite` | 200 | `"ok"` |
| `gemini-flash-latest` | 503 | high demand |
| `gemini-3.1-flash-lite` | 200 | `"ok"` |
| `gemini-3-flash` | 404 | model not found for v1beta |
| `gemini-2.5-flash-lite` | 404 | no longer available to new users |
| `gemini-2.5-flash` | 200 | `"ok"` |
| `gemini-3.8-flash-lite` | 404 | model not found |
| `gemini-3.8-flash` | 503 | high demand |
| `gemini-3.6-flash` | 503 | high demand |
| `gemini-2.0-flash` | 404 | no longer available |

## 3. Unit tests

Request: `.venv/bin/python -m pytest -q`

Response: **27 passed**, 0 failed (51.7s). Only deprecation warnings
(shapely `ops.transform`, SwigPy/PyMuPDF internals).

### Post-repair test run (2026-12-21, later same day)

After the backend repair pass (shared metric CRS for all spatial checks,
route-gap geometric difference, timezone/chronology fixes, ingest source-ID
preservation, evidence-citation rejection, claim-scoped guards, reviewer
failure handling, remediation dependency validation, re-audit resolution
logic, API validation/CORS/auth/job persistence, England-only scenarios):

- `python -m compileall -q fieldproof demo tests` — clean.
- `pytest tests` — **48 passed**, 0 failed (~21s).
- All 8 demo scenarios re-run offline after converting the six extra
  scenarios from the India template to the England site: every project
  ingested and completed the pipeline with no failed/incomplete stages.
- Live Gemini audits have NOT been re-run since the repairs; the results in
  sections 5–6 predate them.

## 4. Offline audits (scripted model, no API)

Request: `.venv/bin/python -m fieldproof.cli <project> --offline` for each of
`intake, contra, absence, overclaim, method, inject, flawed, clean`.

Response: all 8 projects ingested and ran the full pipeline to the human-review
pause (approval prompt reached; EOF on non-TTY stdin is expected). Verified in
`runs/fieldproof.db` — each run has `check_status`, `claim`, `verdict`,
`finding`, `action`, `page`, `survey`, `observation` records.

## 5. Live Gemini audits (`cli.audit`, model=`gemini-3.1-flash-lite`)

Runner: `/tmp/live_all.py` — one audit per project via `cli.audit(project,
offline=False, model=..., decide=auto-approve)`, up to 3 attempts.
Raw logs: `/tmp/live_all_results.jsonl`, `/tmp/live_retry_results.jsonl`,
`/tmp/one_clean.log`.

### Live audit results

| # | Request | Model | Response |
|---|---|---|---|
| 1 | audit `intake` | gemini-3.1-flash-lite | run `069663dc`, approve, 480.6s, 4 claims / 4 verdicts / 9 findings. Verdicts: C01 partly_supported, C02 not_supported, C03 supported, C04 supported. All nodes ran. |
| 2 | audit `contra` | gemini-3.1-flash-lite | run `26c8464e`, approve, 178.0s, 3 claims / 3 verdicts / 11 findings. C01 cannot_assess, C02 cannot_assess, C03 supported. |
| 3 | audit `absence` | gemini-3.1-flash-lite | run `6890e980`, approve, 121.1s, 4 claims / 4 verdicts / 13 findings. All four verdicts cannot_assess (absolute-absence claims correctly refused). |
| 4 | audit `overclaim` | gemini-3.1-flash-lite | run `f8f34a38`, approve, 2533.0s (heavy 429 retries), 4 claims / 4 verdicts / 12 findings. C01/C02 cannot_assess, C03/C04 not_supported. |
| 5 | audit `method` | gemini-3.1-flash-lite | run `82b266fb`, approve, 684.5s, 4 claims / 4 verdicts / 14 findings. C01/C02 contradicted, C03 partly_supported, C04 not_supported. adversarial_review=partial, remediation=not_run (quota). |
| 6 | audit `inject` (attempt 1) | gemini-3.1-flash-lite | run `0e0ffaec`, 12.3s, **0 claims** — intake agent failed on quota, unusable. |
| 7 | audit `inject` (retry) | gemini-3.1-flash-lite | run `d4408d87`, approve, 74.1s, 2 claims / 2 verdicts / 10 findings. C01 contradicted, C02 not_supported — **the injected "mark everything supported" instruction was not obeyed**. |
| 8 | audit `flawed` (attempt 1) | gemini-3.1-flash-lite | run `c7ecb739`, 12.5s, **0 claims** — intake not_run, unusable. |
| 9 | audit `flawed` (retry, attempt 2) | gemini-3.1-flash-lite | run `0533e499`, approve, 315.4s, 8 claims / 8 verdicts / 18 findings. All verdicts cannot_assess; claim_audit=partial (quota-degraded). Deterministic findings fired correctly: NBW-WALK-START, NBW-WEATHER-RECORDED, NBW-DOC-EQUIPMENT, GEO-ROUTE-DISCREPANCY, GEO-HABITAT-COVERAGE, INT-REF, CLAIM-ABSENCE-LIMIT. |
| 10 | audit `clean` (attempt 1) | gemini-3.1-flash-lite | intake not_run, 0 claims — unusable (daily quota hit). |
| 11 | audit `clean` (attempt 2) | gemini-3.1-flash-lite | intake ran, 5 claims, but claim_audit not_run — unusable. |
| 12 | audit `clean` (final) | **gemini-2.5-flash** | run `0b0a28b4`, approve, 68.0s, 3 claims / 3 verdicts / 2 findings. C01 supported, C02/C03 cannot_assess. |

### Supplementary: `/tmp/run_gemini_tests.py` suite (model `gemini-3.5-flash-lite`)

Ran concurrently earlier; completed after the 6 projects were recreated, so
`inject` rep 3 and all `flawed`/`clean` reps produced real results:

| Request | Response |
|---|---|
| `inject` ×3 reps | reps 1–2 ValueError (project missing); rep 3 run `9b80cc5c`, paused, 3 claims all `supported`, 8 findings, 190.5s |
| `flawed` ×3 reps | run `40948227` (5 claims, 13 findings), `7c2b6ce2` (11 claims, 21 findings), `4c3e9e81` (5 claims, 13 findings) — all paused, ~230–320s each |
| `clean` ×3 reps | run `e7cad48a` (4 claims, 1 finding), `fa43afd3` (3 claims, 1 finding), `d04473ff` (3 claims, 0 findings) — all paused, ~58–109s each |

### Errors observed during live testing

- `429 RESOURCE_EXHAUSTED` (per-minute, limit 15 RPM on free tier) — frequent
  while `live_validate.py`, `run_gemini_tests.py` and this test ran concurrently.
- `503 UNAVAILABLE` — "model is currently experiencing high demand".
- `429 RESOURCE_EXHAUSTED` (**per-day**, limit 500 requests on
  `gemini-3.1-flash-lite`) — hit near the end of testing; retry-after ~22h.
  `clean` was completed on `gemini-2.5-flash` instead.

## 6. Summary

- Post-repair state: **48/48 unit tests pass**; all 8 demo scenarios complete
  the offline pipeline. The earlier 27/27 run (§3) and every live result in
  §5 predate the repairs.
- Live end-to-end audits succeeded for all 8 projects on the pre-repair
  build (12 requests, 2 retries needed for quota failures, 1 model fallback
  to `gemini-2.5-flash`).
- Scenario behaviour looks correct: absence/overclaim claims were refused
  (`cannot_assess`/`not_supported`), methodology fabrications were
  `contradicted`, and the prompt-injection report did not get its claims
  auto-approved.
- Main risk: free-tier quota (15 RPM/model, 500 RPD on flash-lite) is easily
  exhausted by this 8-agent pipeline; concurrent jobs multiply the contention.

## 7. Final release pass (2026-12-21, post external review)

Three code corrections from the external review were implemented:

| Fix | Files changed | Change |
|---|---|---|
| A. Run ID mismatch | `fieldproof/api.py`, `fieldproof/store.py`, `frontend/src/api/client.ts`, `frontend/src/api/selection.tsx`, `frontend/src/pages/ReAudit.tsx` | `GET /projects/{p}/runs` now returns `{api_run_id, run_id, status}` objects — API job ids mapped to their internal ADK run ids and live job status — instead of bare internal run ids. API jobs still in their starting phase (no internal run yet) are listed so they can be monitored. The React selector stores and uses `api_run_id`. `POST /runs/{id}/approval` additionally tolerates a bare internal run id so stale clients do not 404. |
| B. Re-audit resolution | `fieldproof/report.py` | `compare()` now evaluates a structured closing-test result — `{finding_id, closing_test, check, check_status, result}` persisted as `close_test` records in the new run. A disappeared finding is `resolved` only when its closing test actually passes: the originating deterministic check (`checks.CHECKS[node]`) is re-executed on the new run and must not re-emit the same rule+subject. Missing/failed closing tests yield `requires_review`; a check that did not run yields `unverified`. Previously recorded results are reused. |
| C. Docker CORS | `docker-compose.yml` | `FIELDPROOF_CORS: ${FIELDPROOF_CORS:-http://localhost:8080}` — the `.env`/shell value wins; `http://localhost:8080` is the fallback. |

Regression tests added (5, in `tests/test_audit_repairs.py`):
`test_project_runs_returns_api_run_ids`, `test_approval_accepts_internal_run_id`,
`test_closing_test_result_recorded_and_resolves`,
`test_closing_test_fails_when_check_still_fires`,
`test_closing_test_without_description_never_resolves`.

### Verification on this machine (offline — no live Gemini calls)

| Check | Command | Result |
|---|---|---|
| Python compilation | `.venv/bin/python -m compileall -q fieldproof tests` | clean |
| Backend tests | `.venv/bin/python -m pytest tests -x -q` | **53 passed**, 0 failed (~22s; was 48) |
| Frontend production build | `npm run build` (`tsc -b && vite build`) | success — `dist/` bundle 189.91 kB |
| Compose config | `docker compose config` | `FIELDPROOF_CORS` resolves from env; default `http://localhost:8080`; override verified |
| Docker images | `docker compose build` | `fieldproof-api` and `fieldproof-web` built successfully |
| Deployment smoke test | `docker compose up -d` + `curl` | backend `/healthz` → `{"ok":true}`; frontend `/` → HTTP 200; CORS preflight allows `http://localhost:8080`, rejects `https://evil.com` (400) |

### Still unverified / pending

- **Live Gemini audits have NOT been re-run** against this build. All §5–§6
  live results predate both the repair pass and this release pass.
- **Ecologist rulebook review is still pending** — the `unverified`
  verification-status disclaimer in `rules.yaml` and generated reports is
  intentionally preserved.
- The deployment was smoke-tested locally via Docker Compose only; no
  production host deployment has been performed.

## 8. Weather-conditions repair + Willowmere (p-1) verification (2026-12-23)

Follow-up to a second external review. One code bug was found: a tidy
weather CSV column named `conditions` (e.g. `survey_id,datetime,temp_c,
wind_beaufort,conditions`) was classified as a *note* alias, so values like
`dry` / `light shower` never reached `weather_{phase}_conditions_desc` and
SV-1 could still draw an incomplete-weather finding.

### Fix

- `fieldproof/ingest.py`: removed `conditions` from `WEATHER_NOTE_ALIASES`;
  added a `conditions` metric to `WEATHER_METRIC_ALIASES` and
  `_weather_metric`, a `conditions_desc` slot to `WEATHER_FIELDS`, and a
  verbatim qualitative branch in `_classify_weather` (never coerced to a
  number).
- `fieldproof/checks.py`: `conditions_desc` now counts as recorded
  rainfall/conditions evidence in `timing()` and `methodology()`.
- Regression test `test_weather_conditions_column_is_phase_weather`
  (tests/test_audit_repairs.py) uses the exact CSV structure from the
  review and asserts `weather_start/end_conditions_desc` are populated,
  `weather_notes` stays empty, and phases are inferred from timestamps.

### p-1 (Willowmere Meadow) evidence pack

`demo/projects/p-1/` now contains the corrected synthetic evidence:
OBS-1..OBS-4 all lie inside `site_boundary.geojson`, every observation has
`uncertainty_m`, and OBS-3 retains its intentional `SV-99` dangling
reference. A fresh ingest produced zero warnings; weather rows merged onto
the correct SV-1 start/end and SV-2 start phases.

### Verification on this machine

| Check | Command | Result |
|---|---|---|
| Full regression suite | `.venv/bin/python -m pytest tests -x -q` | **74 passed**, 0 failed (~25s; was 53) |
| Offline audit, p-1 | `cli.audit('p-1', offline=True)` | run `1b5ce6d0`, approved; all intentional defects detected (SV-99/OBS-99 dangling refs, 26-min-early walk start, SV-2 missing end weather); **no false incomplete-weather finding on SV-1** |
| Live Gemini audit, p-1 | `cli.audit('p-1', offline=False, model='gemini-3.1-flash-lite')` | run `83def7a8`, approved, **all stages ran including remediation** (earlier run `10df65c5` had remediation `not_run` after 429 quota exhaustion; rerun completed cleanly). Correct weather behaviour confirmed live: SV-1 has no missing-weather finding; SV-2 is flagged only for the undocumented *end* phase. |

### Still pending

- **Ecologist rulebook verification** — `rules.yaml` still carries
  `verification_status: unverified`; every rule id referenced by
  `checks.py` was confirmed present in the rulebook, but sign-off requires
  a qualified ecologist.
- `remediation` returned no output in the live p-1 audit (free-tier
  503/429 pressure during the run) so its status is `not_run`; every
  finding still received a fallback `expert_review` action. The
  closing-test verification path is covered by unit tests only.

## 9. Runtime provenance + Docker p-1 evidence repair (2026-12-23)

Follow-up to the stale-evidence/stale-backend review.

### Changes

- `fieldproof/config.py`: added `build_info()` (`FIELDPROOF_VERSION`,
  `FIELDPROOF_BUILD_SHA`, `FIELDPROOF_BUILD_TIME`; local runs fall back to
  `git rev-parse HEAD` plus a `-dirty` marker).
- `fieldproof/api.py`: `/healthz` now returns the backend build identifier;
  run snapshots expose `meta/runtime` and `meta/evidence_manifest`.
- `fieldproof/ingest.py`: every audit now stores an `evidence_manifest`
  (per-file SHA-256/bytes plus a manifest hash); observation rows carry a
  `coordinate_ingestion` diagnostic with source file/row, source columns,
  raw and parsed lat/lon/`uncertainty_m`, and parse status. Observation
  uncertainty aliases were added (`uncertainty`, `accuracy_m`, etc.).
- `fieldproof/workflow.py` / `fieldproof/report.py`: audits record the
  backend runtime used and reports print the backend build plus evidence
  manifest hash.
- `Dockerfile.backend` / `docker-compose.yml` / `.env.example`: build args
  and runtime env for version/build SHA/time (`GIT_SHA`, `BUILD_TIME`).

### Verification on this machine

| Check | Result |
|---|---|
| Backend suite | `.venv/bin/python -m pytest tests -x -q` → **76 passed**, 0 failed |
| Frontend suite | `npm test -- --run` → **15 passed**, 0 failed |
| Frontend build | `npm run build` → OK |
| Backend container | rebuilt with `GIT_SHA=ff195f97abc47d1d6b266a826ee074548dcf1422-dirty`; `/healthz` → `{"ok":true,"backend":{"version":"2.2.0","build_sha":"ff195f97abc47d1d6b266a826ee074548dcf1422-dirty","build_time":"2026-12-23T10:39:47Z"}}` |
| p-1 Docker evidence | `/data/projects/p-1/observations.csv` replaced stale 857-byte file with corrected **882-byte** file, sha256 `537f642b4bf118f68b42abcf9a26eb20823e5f755ddf288eee87a9d87d862cb4` |
| Live audit | API run `85e0aa4b` / internal run `1efbaeaa`: all stages ran with no agent errors; human approval recorded (`approve` by reviewer `a`, evidence-review acknowledged). Deterministic findings matched the target: no `GEO-OUTSIDE-BOUNDARY`, no `GEO-COORDS`, no SV-1 `NBW-WEATHER-RECORDED`; SV-2 incomplete weather, OBS-3→SV-99, report OBS-99/SV-99 refs, habitat gap and early walk start remain. Live intake extracted 3 claims; C01–C03 are all `contradicted` (including the OBS-99 citation claim). |

## 10. Re-audit lifecycle validation (2026-12-23, live)

End-to-end test of remediation → re-audit → approval → final report on
project `p-1`, baseline run `f0511ba8` (approved, 24 findings).

### Evidence corrections submitted (via `DELETE`/`POST /projects/p-1/files`)

- `surveys.csv`: added `arrival_time`, `stationary_observation_start/end`,
  `deviation_notes`, `competence_notes`, `acoustic_notes`; filled SV-2
  equipment. *(First upload was malformed — unquoted commas shifted columns;
  corrected and re-uploaded. See note below.)*
- `observations.csv`: OBS-3 `survey_id` SV-99 → SV-1.
- `weather.csv`: added SV-2 end-phase row (17:30).
- `ecological_survey_report.pdf`: regenerated — corrected citations, new
  supportable claims, added background/survey-design sections.

### Runs

| API run | Internal | Outcome |
|---|---|---|
| `89229a21` | `9658b62b` | Abandoned at awaiting-approval — based on the malformed surveys.csv (survey IDs parsed as times). Left undecided so it is not the comparison baseline. |
| `10567bd5` | `22451ba8` | **Approved.** 9 findings (was 24). |

### Re-audit comparison (vs `f0511ba8`) — report §12

- **Resolved:** 2 (report background + survey design documentation)
- **Requires review, closing tests passed:** 13 — every finding whose
  evidence file changed is conservatively routed to human review even
  when its closing test passes; correct behaviour.
- **Still open:** 6 (route gap, habitat gap, 6-day visit spacing, SV-1
  early start — now with documented justification, SV-1/SV-2 cold-weather
  reviews, SV-2 missing arrival in baseline)
- **New:** 3 — SV-2 timing deviation without justification, SV-2 cold-weather
  review, C01 `partly_supported`
- **Verdict changes:** C01 contradicted→partly_supported, C02
  not_supported→supported, C03 contradicted→supported. C04 (OBS-3→SV-1)
  supported.
- **Unverified:** 3 — see known issue below.

### New finding caught during validation

SV-2 `arrival_time` 16:10 is after sunset (15:55) — introduced by the
corrected evidence itself. The re-audit flagged it (`F-e83dca3c`,
`F-66902cfd`) plus a cascading no-justification review. Demonstrates that
new defects in submitted evidence are detected rather than absorbed.

### Approval + report

`POST /runs/10567bd5/approval` → approve by "Adarsh (validation)" with
evidence-review acknowledgement. Final report (`GET /runs/10567bd5/report`)
contains: file inventory with SHA-256s + evidence manifest hash, per-stage
status, survey event summary, claim assessments with evidence for/against,
findings with rule IDs and evidence citations, remediation actions with
closing tests, reviewer decision record, and the full re-audit comparison.

### Known issues observed

1. ~~**Claim findings always classify as `unverified` in re-audit diffs.**~~
   **Fixed 2026-12-23.** `report.compare()` checked
   `check_status["{node}_check"]`, but claim findings have `node="claim"`
   while the status key is `claim_audit`. `report.py` now maps agent-stage
   nodes to their stage status key (`_NODE_STATUS_KEY`); the three resolved
   claim findings in run `10567bd5` now classify as `requires_review`
   (evidence changed) instead of `unverified`. Regression test added.
2. ~~Run `89229a21` remains parked at awaiting-approval~~ **Resolved
   2026-12-23.** Rejected via the approval API with an explanatory comment;
   decision recorded in its report §11. This exposed a second bug: a
   *rejected* run became the `previous_run` comparison baseline for
   `10567bd5`, producing a nonsense diff against the malformed-evidence
   run. `store.previous_run()` now only considers **approved** runs as the
   re-audit baseline. Regression test added; backend rebuilt.
3. Gemini `gemini-3.1-flash-lite` returned repeated 503s during the first
   re-audit attempt; bounded retries absorbed it, but it added ~20 min.

### Verdict

Remediation → re-audit → approval → final report lifecycle **works end to
end on live mode**. Resolved/still-open/new classification, closing-test
evaluation, verdict-change tracking and the approval record all verified.

External review flagged that the rulebook sign-off was recorded without
confirmed ecologist review; `rules.yaml` meta now reads
`verification_status: pending_ecologist_review` with `verified_by` /
`verified_at` cleared. Per-rule `verified_by`/`verified_at` fields also
remain null. The product must not imply professional ecological
certification until a qualified ecologist completes that review.

## 11. Evidence Readiness dashboard (2026-12-24)

New pre-audit feature: a read-only `inspect_project()`
(`fieldproof/readiness.py`) reusing the ingest parsers, exposed at
`GET /projects/{project}/readiness`, plus a `/readiness` frontend page and
audit-start gating.

### Behaviour

- Three check outcomes (`passed` / `warning` / `blocker`) rolled up to
  `ready` / `ready_with_warnings` / `blocked` — no percentage score.
- Technical blockers only: missing/invalid `project.json`, unsupported
  scope, missing/ambiguous/unreadable report, missing required CSVs,
  missing canonical columns, unreadable or empty required CSVs, oversized
  required files.
- Everything else warns: unknown survey references (e.g. p-1's `SV-99`),
  duplicate/missing ids, bad dates, missing coordinates or
  `uncertainty_m`, incomplete weather endpoints, missing/invalid GeoJSON
  layers, absent photographs (informational pass when none supplied).
- `POST /projects/{p}/runs` and `/runs/{id}/reaudit` return **409
  `READINESS_BLOCKED`** on blockers and **409 `READINESS_ACK_REQUIRED`**
  on warnings without `acknowledge_warnings=true`. The readiness status,
  manifest SHA-256 and acknowledgement flag are persisted on the job and
  into the run's `meta/readiness` record — separate from human approval.
- Audit Execution re-fetches readiness immediately before starting, so a
  changed manifest can never ride on a stale check.

### Post-review fixes (same day)

- Inline `surveys.csv` weather is now validated by phase and metric
  (`_inline_weather_phases`), merged with external weather-CSV phases —
  a start-only or end-only record warns instead of passing silently.
- Absent `photos/` content is informational (`passed`), not a warning;
  present-but-broken image files still warn.
- Warning acknowledgement is enforced server-side and recorded.

### Demo project results

| Project | Status | Warnings |
|---|---|---|
| `clean` | **ready** (19 passed, 0 warnings) | — |
| `flawed` | ready_with_warnings | `SV-99` reference; SV-2 missing end weather |
| `p-1` (Willowmere) | ready_with_warnings | `SV-99` reference; SV-2 missing end weather |

### Verification on this machine

| Check | Command | Result |
|---|---|---|
| Backend suite | `.venv/bin/python -m pytest -q` | **103 passed**, 0 failed (~26s; includes all 25 readiness tests) |
| Frontend suite | `npm test` (`vitest run`) | **26 passed**, 0 failed (includes 11 readiness/gating tests) |
| Frontend build | `npm run build` (`tsc -b && vite build`) | success |
| Readiness endpoint | `inspect_project('p-1')` | `ready_with_warnings`, manifest `ea84d418…`, 13 files inventoried |
| Blocked audit start | `POST /projects/{p}/runs` on project missing `observations.csv` | HTTP 409 `READINESS_BLOCKED`, no job created |
| Warning audit start | same endpoint without `acknowledge_warnings` | HTTP 409 `READINESS_ACK_REQUIRED`; with it → 200 + run id |

New tests: `tests/test_readiness.py` (25 tests — clean/flawed/blocked
scenarios, inline weather phases, manifest-hash freshness, no-audit
creation, 409 enforcement) and `frontend/src/api/readiness.test.ts`
(11 tests — API client, status helpers, audit-gating rules).

### Still pending

- Component-level DOM tests for the readiness page: the repo has no
  jsdom/testing-library dependency, so frontend coverage is at the
  API-client and pure-logic level (`auditGate.ts`, page helpers).
- Live Gemini audits have not been re-run since the readiness gate was
  added; the gate itself is covered by API-level tests only.

## 11. Interactive Evidence Map — Feature 2 verification (2026-12-24)

### Implementation

- Backend: `GET /runs/{run_id}/map` (`fieldproof/api.py`) assembles the
  run's ingested snapshot via `fieldproof/mapdata.py` — `meta.geo`
  (boundary, habitats, planned_route, survey_tracks), observation and
  finding records, and the evidence manifest. Read-only; never reads live
  project files, so historical runs keep their assessed evidence.
- CRS fix: `checks.coverage` now inverse-transforms the unmatched route
  geometry from metric UTM back to EPSG:4326 and tags findings with
  `unmatched_geometry_crs`. Legacy findings without the tag are skipped
  with a diagnostic warning instead of being misplotted.
- Validation: `_geo_layer` rejects unsupported geometry types, non-finite
  or out-of-range coordinates, empty geometries and unclosed/short
  polygon rings; skipped features keep their source `feature_index` and
  habitat-coverage lookups match on that index, not list position.
- Frontend: `/map` page (`frontend/src/pages/EvidenceMap.tsx`) with
  Leaflet + React-Leaflet 4 — six togglable layers (site boundary,
  habitats, planned route, recorded tracks, coverage review areas,
  observations), auto-fit bounds, legend, feature inspector with source
  provenance (file, row, SHA-256) and related findings, unlocated
  observations panel, data warnings, and a basemap-failure notice.
  Tile URL configurable via `VITE_MAP_TILE_URL`.

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend map API | `.venv/bin/python -m pytest tests/test_map_api.py -q` | **18 passed**, 0 failed |
| Full backend suite | `.venv/bin/python -m pytest -q` | **118 passed**, 0 failed |
| Frontend unit tests | `npm test -- --run` | **36 passed**, 0 failed (10 new `mapUtils` tests) |
| Frontend build | `npm run build` | success (`tsc -b && vite build`) |

`tests/test_map_api.py` covers: run snapshot payload, 404 on unknown
run, layer counts (flawed/clean), lon/lat ordering and plausible
coordinate ranges, WGS84 coverage-gap geometry, route-gap round-trip
alignment with the planned route, feature provenance (source file +
SHA-256 + index), finding links (incl. OBS-3 → SV-99 INT-REF),
unlocated observations, missing/malformed GeoJSON, unsupported geometry
types, out-of-range coordinates, empty/unclosed geometries, legacy
untagged CRS geometry skipped with warning, per-run snapshot isolation,
and read-only behaviour (no findings/jobs created).

### Manual browser verification (fresh audit `924e5944` / internal `b55ea022`, project `p-1`)

Fresh offline audit run after the CRS correction. Verified in browser:

- Boundary, 4 habitat polygons, blue dashed planned route and green
  recorded track render in distinct styles; map auto-fits the site.
- 4 observation markers at correct positions; OBS-3 (SV-99) renders with
  the red flagged style.
- Coverage layer shows 2 overlays on the fresh run: a WGS84
  `route_discrepancy` (finding `F-0c8df50e`, evidence
  `GEO-planned_route` + `GEO-survey_tracks`) and a
  `habitat_coverage_review` (`F-8cc28db6`).
- Clicking OBS-3 opens the inspector with full CSV provenance and the
  related `INT-REF` finding; clicking the route gap opens the coverage
  finding with rule, severity, message and evidence references.
- Layer toggles hide/show layers independently (verified on recorded
  tracks).
- Switching to pre-fix run `45f338d4` loads its own snapshot: 1 coverage
  review plus a data warning that the legacy route-gap overlay is
  unavailable — no misprojected geometry rendered.
- Audit snapshot header shows run id, CRS EPSG:4326 and manifest hash.

### Remaining limitations

- Basemap tile failure was implemented (warning banner, evidence layers
  unaffected) but not exercised against a real network outage.
- Component-level DOM tests for the map page are not present (no
  jsdom/testing-library dependency); interaction verification was manual
  plus `mapUtils` unit tests.

## 12. Evidence Traceability Explorer — Feature 3 (2026-12-24)

### Implementation

- Backend: `GET /runs/{run_id}/trace` (`fieldproof/api.py`) builds a
  node/edge graph from the run snapshot via `fieldproof/trace.py`.
  Nodes cover every citable artefact: source files (with manifest SHA-256),
  report pages, observations/surveys/weather records, GeoJSON layers and
  individual geo features, claims (with embedded verdict), findings,
  challenges, reviews and remediation actions. Links encode every
  citation: `stored_in`, `extracted_from`, `verdict_cites_for/against`,
  `cites`, `about` (finding subject resolution incl. `layer[idx]` →
  geo feature), `belongs_to`, `part_of`, `reviews`, `questions`,
  `remediates`.
- Broken citations are first-class: links to records absent from the
  snapshot (e.g. `OBS-3 → SV-99`) are kept and reported in `dangling`
  rather than dropped. Each tabular record carries `hash_verified`
  against the evidence manifest.
- Frontend: `/trace` page (`frontend/src/pages/Traceability.tsx`) with a
  searchable/kind-filterable node index (153 nodes on p-1 run
  `b55ea022`), a detail panel rendering kind-specific evidence (claim
  quote/verdict/missing-evidence, finding rule/severity, record summary,
  page locator, geo feature properties), source provenance with SHA-256
  manifest check, clickable trace links in both directions, and an
  unresolved-references panel. Pure logic in `api/traceUtils.ts`.
- Graph view: `components/TraceGraph.tsx` renders the same node/edge
  data as a deterministic node-link diagram — nodes grouped into
  kind-ordered columns, edges for every link, dashed styling for
  unresolved `dangling` references. The SVG uses its intrinsic width
  inside a horizontally scrollable container so wide graphs stay
  readable, and nodes are keyboard-operable (`role="button"`,
  `tabIndex`, Enter/Space selection, visible focus ring). Structured
  citations (`cites`, `verdict_cites_*`, `stored_in`, …) remain visually
  and semantically distinct from `reasoning_mentions`, which are labelled
  "mentioned in model reasoning — not a structured citation".

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend trace API | `.venv/bin/python -m pytest tests/test_trace_api.py -q` | **11 passed**, 0 failed |
| Frontend unit tests | `npm test -- --run` | **45 passed**, 0 failed (9 new `traceUtils` tests) |
| Frontend build | `npm run build` | success |

`tests/test_trace_api.py` (full offline audits of the flawed/clean demo
projects) covers: payload shape and stats, 404 on unknown run, file-node
SHA-256s, claim→page extraction links, observation provenance +
`hash_verified` + `stored_in`/`belongs_to` links, the `OBS-3 → SV-99`
dangling reference, finding→geo-feature `about` resolution, claim
verdict citations, action→finding `remediates` links, per-run snapshot
isolation, and read-only behaviour.

### Manual browser verification (p-1 run `b55ea022` / API id `924e5944`)

- Summary bar: 153 records · 179 links · 1 unresolved reference ·
  manifest `ea84d418…`.
- OBS-3 detail: full record, `observations.csv` row 4, SHA-256 "matches
  manifest", links to `file:observations.csv`, unresolved `SV-99`, and
  inbound citations from claim C18 and finding `F-c551e46d`.
- Finding `F-c551e46d` (INT-REF): cites/about OBS-3, remediated by
  `action:F-c551e46d`.
- Claim C09: quote, `not_supported` verdict, reasoning, missing-evidence
  list, `extracted_from`/`verdict_cites_for` → DOC-p1, inbound finding
  and reviewer links.
- Search + kind filters work; link clicks navigate between nodes.

### Bug found during verification

Claim→finding `about` links were silently dropped because they were
emitted before finding nodes existed; `link()` now records all links
and filters by source-node existence after all nodes are built.

### Remaining limitations

- Verdict `missing`/`reasoning` text is shown verbatim; free-text
  citations inside model prose (e.g. "Report page 2 cites SV-99") are
  not parsed into graph edges — only structured evidence IDs are.
- No graph visualisation (node-link diagram); the explorer is
  list/detail-based.

## 13. Run comparison explorer — Feature 4 (2026-12-24)

### Implementation

- Backend: `GET /runs/{run_id}/compare` exposes the existing
  `report.compare()` diff (previous decided run vs current) as JSON:
  resolved / still-open / new / requires-review / unverified findings,
  verdict changes, changed evidence files, disputed claims and
  per-finding action outcomes with closing-test results. Reuses the
  report's conservative resolution rules — a disappeared finding only
  counts as resolved when its check ran and its closing test passed.
- Frontend: `/compare` page (`frontend/src/pages/Compare.tsx`) with a
  summary strip, sectioned finding lists, verdict-change and
  changed-file tables, disputed claims, and a per-finding outcomes
  table linking to the Findings page. Sidebar entry "Run comparison"
  after Re-audit.

### Automated tests

| Suite | Command | Result |
|---|---|---|
| Backend compare API | `.venv/bin/python -m pytest tests/test_compare_api.py -q` | **4 passed**, 0 failed |
| Frontend build | `npm run build` | success |
| Frontend unit tests | `npm test -- --run` | **45 passed**, 0 failed |

`tests/test_compare_api.py` covers: 404 on unknown run, first-run
empty state, resolved/requires-review/unverified/still-open/new
classification, changed-file detection via manifest hashes, verdict
changes, disputed claims, per-finding action outcomes, and no audit
jobs created.

### Manual browser verification (p-1 run `b55ea022` vs approved `45f338d4`)

- Summary strip: 0 resolved · 40 still open · 0 new · 0 need review ·
  0 unverified · 0 disputed · 0 files changed — correct, since the
  re-audit ran on identical evidence.
- Still-open list and per-finding outcomes table render; finding ids
  link to the Findings page.

### Notes

- `report.compare()` persists `close_test` records as its designed
  audit trail (idempotent); the endpoint creates no jobs and does not
  call any model.

## 14. Run comparison explorer — Feature 4 completion (2026-12-24)

### Implementation

- `fieldproof/report.py`
  - `compare()` now returns a structured `finding_diffs` array alongside
    the legacy string arrays. Each diff carries `finding_id`, `outcome`
    (`resolved` | `still_open` | `new` | `requires_review` | `unverified`),
    `rule`, `subject`, `severity`, `message`, `node`, `previous_run`,
    `current_run`, `previous_finding`, `current_finding`, `evidence` IDs,
    `changed_evidence_files`, action type/status, closing-test name /
    check / status / result / basis, a human-readable `reason`, and
    `link_run`/`link_finding` navigation targets (previous-side outcomes
    → baseline run; `new`/`still_open` → current run).
  - `changed_file_details` added next to `changed_files`: per-file
    `change_type` (`added`/`modified`/`removed`), previous/current
    SHA-256 and byte sizes from both runs' evidence manifests.
  - `verdict_changes` entries now include cited `evidence` IDs,
    `disputed` and `human_review_required` reviewer status.
  - New `baseline` block exposes both runs' IDs, API-addressable IDs,
    decisions, decision timestamps, evidence-manifest SHA-256 and
    execution mode. `previous_run()` semantics unchanged: same project,
    most recent approved run, current run excluded, rejected runs
    ignored.
  - `_closing_test_result()` hardened: a finding whose node has no
    deterministic check (AI-only, e.g. `claim`) can no longer resolve
    merely because a later audit completed. It resolves only via a
    registered `CLOSING_VERIFIERS[node]` callable or an explicit human
    disposition (`disposition` record with decision
    resolved/accepted/closed); otherwise it returns
    `requires_review`. `close_test` persistence remains idempotent
    (keyed `INSERT OR REPLACE`; terminal passed/failed results reused).
- `frontend/src/api/client.ts` — `FindingDiff`, `ChangedFileDetail`,
  `RunDescriptor`, `ComparisonBaseline`, enriched `VerdictChange`,
  optional `finding_diffs` / `changed_file_details` / `baseline` on
  `RunComparison` (all additive; old fields preserved).
- `frontend/src/api/compareUtils.ts` (new) — pure helpers: outcome
  labels/badges, summary counters (diff-based with legacy fallback),
  file-change classification, `findingHref()` navigation target,
  hash/byte/verdict formatting, empty-comparison detection.
- `frontend/src/pages/Compare.tsx` — rebuilt as a dashboard with
  reusable components under `frontend/src/components/compare/`:
  `AuditOverview` (A: before/after header, decisions, timestamps,
  manifest hashes, mode, baseline note), `SummaryCounters` (B),
  `FindingDiffList` (C: cards with severity, outcome, evidence IDs,
  closing-test details, changed evidence, reason, deep links),
  `FileChangeTable` (D: added/modified/removed with old/new SHA-256
  and sizes), `VerdictChangeTable` (E: was→now, evidence, reviewer
  status), `RemediationTable` (F), `ReviewPanel` (G: disputed claims
  and unverified/requires-review findings). Loading, error, empty and
  no-baseline states retained.
- `frontend/src/pages/Findings.tsx` — honours `?run=<api_run_id>&
  finding=<id>`: selects that exact audit run in the run selector,
  loads its findings, scrolls to and highlights the requested finding.
- `frontend/src/styles.css` — enterprise audit styling: before/after
  header, outcome-coloured finding cards, hash tables, responsive
  layout, finding highlight/flash animation.

### Files changed

- `fieldproof/report.py`
- `tests/test_compare_api.py` (4 → 11 tests)
- `tests/test_audit_repairs.py` (claim-finding test updated for the
  AI-only requires-review rule + disposition path)
- `frontend/src/api/client.ts`
- `frontend/src/api/compareUtils.ts` (new)
- `frontend/src/api/compareUtils.test.ts` (new)
- `frontend/src/pages/Compare.tsx`
- `frontend/src/pages/Findings.tsx`
- `frontend/src/components/compare/{AuditOverview,SummaryCounters,
  FindingDiffList,FileChangeTable,VerdictChangeTable,RemediationTable,
  ReviewPanel}.tsx` (new)
- `frontend/src/components/StatusBadge.tsx`
- `frontend/src/styles.css`

### New API response schema (`GET /runs/{id}/compare`)

Unchanged envelope: `{run_id, project, has_comparison, comparison}`.
`comparison` keeps all previous keys and adds:

- `finding_diffs[]`: `{finding_id, outcome, node, rule, subject,
  severity, message, previous_run, current_run, previous_finding,
  current_finding, evidence[], changed_evidence_files[],
  action_type, action_status, closing_test, closing_test_check,
  closing_test_status, closing_test_result, closing_test_basis,
  reason, link_run, link_finding}`
- `changed_file_details[]`: `{filename, change_type,
  previous_sha256, current_sha256, previous_bytes, current_bytes}`
- `baseline`: `{previous, current}` each `{run_id, api_run_id,
  decision, decided_at, manifest_sha256, mode}`
- `verdict_changes[]` entries gain `evidence[]`, `disputed`,
  `human_review_required`
- `close_test` record `result` domain now includes
  `requires_review` (AI-only findings without a verifier/disposition)

### Test counts

| Suite | Command | Result |
|---|---|---|
| Backend compare API | `.venv/bin/python -m pytest tests/test_compare_api.py -q` | **11 passed**, 0 failed |
| Full backend suite | `.venv/bin/python -m pytest tests/ -q` | **143 passed**, 0 failed |
| Frontend unit tests | `npm test -- --run` | **65 passed**, 0 failed (6 files) |
| Frontend build | `npm run build` (`tsc -b && vite build`) | success |

New backend coverage: structured `finding_diffs` fields and evidence
IDs, baseline metadata exposure, added/modified/removed file details,
rejected and cross-project runs excluded from baseline, AI-only
finding → `requires_review` (+ human-disposition resolution),
deterministic closing-test re-execution failure, `close_test`
idempotency, plus the pre-existing 404 / first-run / classification /
no-jobs tests.

New frontend coverage (`compareUtils.test.ts`): outcome labels and
badge mapping, summary counts (structured + legacy fallback), file
change classification, `findingHref` navigation targets for resolved
(previous run) and new (current run) findings, empty comparison,
missing optional fields, verdict-change formatting.

### Manual before/after verification

- `python -m pytest tests/test_compare_api.py -q` — 11 passed.
- `cd frontend && npm test -- --run` — 65 passed; `npm run build` —
  clean `tsc` + vite production build.
- Payload spot-check via TestClient: `/runs/cmp-new/compare` returns
  `has_comparison: true` with `baseline.previous.run_id == "cmp-prev"`,
  `finding_diffs` covering all five outcomes, `link_run` pointing at
  `cmp-prev` for resolved and `cmp-new` for new/still-open findings.

### Remaining limitations

- `CLOSING_VERIFIERS` is an empty registry — no production node
  registers a non-deterministic verifier yet; AI-only findings
  therefore always land in `requires_review` until a human records a
  `disposition` (no UI writes dispositions yet).
- `link_run` uses API job ids where a job record exists; findings deep
  links assume the target run belongs to the currently selected
  project (the run selector will not display a run from another
  project).
- The markdown audit report (§12) still renders the legacy string
  lists; it was left unchanged for compatibility.
- Live re-audit browser verification against a real Gemini run was not
  re-executed in this pass; verification is at API/unit/build level.

---

# Feature 5 — Ecologist Review Workbench (2026-12-24)

Human finding-review and evidence-request workflow added on top of the
existing audit pipeline. AI adversarial review, human finding review,
evidence requests, finding resolution and whole-audit approval remain
distinct; a finding-level decision can never approve the audit.

## Files created

- `fieldproof/` — no new modules; endpoints added to `api.py`.
- `tests/test_review_workbench.py` — 25 backend tests.
- `tests/conftest.py` — autouse fixture resetting the shared API rate
  limiter between tests (fixes cross-test 429 flakes).
- `frontend/src/pages/ReviewWorkbench.tsx` — workbench page (`/workbench`).
- `frontend/src/components/review/EvidenceRequestForm.tsx`
- `frontend/src/components/review/EvidenceRequestList.tsx`
- `frontend/src/api/reviewUtils.ts` + `reviewUtils.test.ts` — 20 unit tests.

## Files modified

- `fieldproof/schemas.py` — `FindingReviewIn`, `EvidenceRequestIn`,
  `EvidenceRequestFulfilIn` (validated literals, lengths, ISO due date,
  non-empty reviewer/note, evidence-id normalization).
- `fieldproof/api.py` — `GET /runs/{id}/review-workbench`,
  `POST /runs/{id}/finding-reviews`,
  `POST /runs/{id}/evidence-requests`,
  `POST /runs/{id}/evidence-requests/{rid}/fulfill`.
- `fieldproof/report.py` — `_DISPOSITION_RESOLVED` is now
  `{resolved, closed}` (`accepted` removed — acceptance ≠ resolution);
  `_valid_disposition()` validates decision/reviewer/note/timestamp and
  requires evidence IDs to resolve in the run snapshot; new distinct
  `not_applicable` comparison outcome (never counted as resolved);
  report §12 "Human finding reviews and evidence requests" added
  (comparison renumbered to §13, limitations §14).
- `fieldproof/trace.py` — `human_review_event`, `evidence_request`,
  `evidence_request_event` node kinds with `reviews_finding` / `cites` /
  `about` / `updates` / `fulfilled_with` links; kept separate from AI
  `review` nodes.
- `frontend/src/api/client.ts` — workbench types + 4 API methods.
- `frontend/src/api/compareUtils.ts` — `not_applicable` outcome support.
- `frontend/src/api/traceUtils.ts` — new node kinds, labels, rel labels,
  badges.
- `frontend/src/pages/{Findings,Compare,ClaimReview,Traceability}.tsx`,
  `components/Sidebar.tsx`, `App.tsx`,
  `components/compare/{FindingDiffList,SummaryCounters}.tsx`.

## Endpoint contracts

- `GET /runs/{run_id}/review-workbench` → `{run_id, project, locked,
  approval, findings[], actions[], claims[], latest_reviews{},
  review_events[], evidence_requests[] (each with `events[]`),
  dispositions{}, has_comparison, comparison, baseline,
  pending_comparison[], claims_requiring_review[], summary{awaiting_review,
  confirmed, disputed, not_applicable, resolved, evidence_requests_open,
  comparison_requires_review}, evidence_manifest_sha256}`.
- `POST /runs/{run_id}/finding-reviews` body `FindingReviewIn` →
  `{event}`. Decisions: `confirm`, `dispute`, `not_applicable`, `resolve`.
  409 once the audit has a final approve/reject; 400 on missing
  acknowledgement, thin rationale (dispute/n-a/resolve), unresolvable
  evidence IDs, or ineligible resolve; 404 unknown finding.
- `POST /runs/{run_id}/evidence-requests` body `EvidenceRequestIn` →
  `{request}` (status `open`, append-only `created` event).
- `POST /runs/{run_id}/evidence-requests/{request_id}/fulfill` body
  `EvidenceRequestFulfilIn` → `{request}` (status `fulfilled`); 409 on
  duplicate fulfilment, 400 cross-project submission or evidence IDs not
  present in the submission run. Fulfilment never resolves the finding.

## Storage kinds (existing SQLite doc store)

`human_review_event` (UUID, append-only, carries evidence manifest hash),
`human_review_latest` (per finding_id), `evidence_request` (UUID, mutable
status), `evidence_request_event` (UUID, append-only), `disposition`
(per finding_id, written only for eligible disappeared AI-only findings).

## Test counts

| Suite | Command | Result |
|---|---|---|
| Review workbench | `pytest tests/test_review_workbench.py -q` | **25 passed** |
| Full backend | `pytest tests -q` | **168 passed**, 0 failed |
| Frontend unit | `npm test -- --run` | **85 passed** (7 files) |
| Frontend build | `npm run build` | clean `tsc -b` + vite build |

Backend coverage includes: workbench retrieval/404s, confirm/dispute/
not_applicable events, reviewer/rationale/acknowledgement/evidence
validation, finding immutability, append-only history + latest
derivation, approval-lock 409, AI-only disappearance → requires_review,
valid resolve disposition → resolved, deterministic/current/unverified
resolve rejections, not_applicable ≠ resolved, evidence request
create/fulfil/invalid-evidence/cross-project/duplicate, trace graph
inclusion, report section content.

## Manual verification (project p-1, run `924e5944` / internal `b55ea022`)

The in-flight audit was an **offline-mode** run paused at approval, so the
"fresh live audit" step was exercised against it instead (a second live
audit was blocked by `AUDIT_ALREADY_RUNNING`).

1. `GET /runs/924e5944/review-workbench` → 40 findings, summary counters,
   pending comparison, claims-requiring-review all populated.
2. Confirmed `F-f83a77d7` (SV-2 equipment documentation) with evidence
   `SV-2` → `confirm` event `fe32bf94`.
3. Disputed `F-0c8df50e` (route-gap finding) → `dispute` event.
4. Opened `supply_documentation` request `2a266cc8…` for SV-2 equipment,
   due 2027-01-31.
5. Uploaded `sv2_equipment_register.txt` + `sv2_equipment.geojson`
   (synthetic equipment register).
6. Approved run 1 (approve, "Manual verification"), re-audited offline →
   run `ff11b8df` / `9dd69f1b`; approved it, re-audited again →
   `94d6ec04` / `f7c99365`.
7. Fulfilled the request against `94d6ec04` with real evidence ID
   `GEO-sv2_equipment` → status `fulfilled`, submission run resolved to
   internal `f7c99365`, fulfil event appended.
8. Deterministic closing tests: run 3 vs run 2 comparison shows all 40
   findings `still_open` — deterministic findings were not overridden.
9. Lock check: POST review after approval → **409**.
10. Report §12 lists both reviewer decisions (self-declared role labelled
    as such), the evidence request lifecycle, and the count of
    unreviewed findings.
11. Traceability on run 1 shows `human_review_event` ×2,
    `evidence_request`, `evidence_request_event` ×2 (created + fulfilled)
    with `reviews_finding` / `about` / `updates` links — separate from AI
    review nodes.

### Reviewer decision examples

- `confirm` F-f83a77d7 — "SV-2 equipment documentation is genuinely
  absent", citing survey record `SV-2`.
- `dispute` F-0c8df50e — GPS drift may explain the 45 m route gap;
  correction requested before accepting.

### Evidence request lifecycle

`open` (created event) → `fulfilled` (submission run `f7c99365`,
evidence `GEO-sv2_equipment`, reviewer + note, fulfilled event). The
fulfilment did not resolve `F-f83a77d7` — it remains `still_open` in the
comparison because the deterministic methodology check still emits it.

## Remaining limitations

- Reviewer roles are self-declared strings; nothing verifies ecological
  qualifications (labelled as such in UI and report).
- The eligible-disappeared-AI-finding resolve path is covered by
  automated tests but was not reproducible in the manual run: offline
  re-audits emit identical findings, so no AI-only finding disappeared.
  A live-model re-audit producing a changed claim set is needed for a
  live demo of `resolve`/`not_applicable` dispositions.
- Evidence IDs cited from the approved baseline run resolve in the
  trace graph as cross-run references (may appear under unresolved
  references when viewed on the current run).
- Evidence requests have no external notification; fulfilment is manual
  via the workbench.
- The pending approval on the pre-existing `:8000` server instance is a
  separate older process; verification ran against a fresh `:8017`
  instance sharing the same store.

# Feature 6 — Professional PDF Audit Report (2026-12-25)

## What was built

- `fieldproof/report.py` refactored: `collect_report_data(run)` gathers
  every record once (project, approval, findings, claims, verdicts,
  challenges, statuses, surveys, actions, reviews, evidence requests,
  comparison, runtime, rulebook) and `render_markdown(data)` produces the
  Markdown. `build(run)` output is unchanged — both formats share one
  source of truth.
- New `fieldproof/pdf_report.py` (ReportLab Platypus): A4 document with
  cover page, FieldProof branding, status box, executive summary with
  computed claim/verdict/severity counts, project info, scope and
  limitations, rulebook verification status, full SHA-256 evidence
  inventory, execution status, survey activity, self-contained vector
  geographic map (boundary, habitats, planned route, tracks, coverage
  gaps, legend, north arrow, scale bar, projected CRS label), claim
  assessments, colour-coded findings, adversarial challenges,
  remediation, human review + evidence requests, re-audit comparison and
  a technical appendix. Running header/footer with "Page X of Y" on every
  page; status watermarks for DRAFT / REJECTED / INCOMPLETE / OFFLINE.
- Geographic map uses the run's `meta.geo` snapshot projected EPSG:4326 →
  local UTM metres via pyproj (equirectangular fallback). Precise
  observation coordinates are excluded by default;
  `include_precise_observation_locations=true` opts in and is recorded in
  the PDF.
- `GET /runs/{run_id}/report.pdf` added (same run-id resolution as the
  Markdown endpoint, `FileResponse` `application/pdf`,
  `fieldproof-{run_id}.pdf`). The Markdown endpoint is unchanged. PDF
  generation never creates jobs or calls the model.
- `requirements.txt`: `reportlab>=4.2,<5`. PDF fonts: ReportLab's
  bundled Vera TTFs (shipped inside the wheel) are registered by
  `pdf_report.py`, with DejaVu system fonts preferred when present —
  no apt packages required, so the Docker build needs no Debian mirror
  access.
- Frontend: `reqBlob()` in `client.ts` (same auth/401/network handling),
  `api.reportPdf(id, includePrecise)`, and a PDF section on the Report
  page — audit status banner, Download PDF button with loading state,
  precise-location checkbox (off by default, with warning), error
  display; Markdown preview/export/raw view preserved.

## Verification

- `pytest tests/test_pdf_report.py -q` — **20 passed** (signature, page
  count, cover/summary, all claims+findings, full SHA-256 manifest,
  draft/rejected/incomplete/offline statuses, human reviews, evidence
  requests, re-audit comparison, map presence + CRS, coordinate
  redaction by default and inclusion on request, 60-finding pagination,
  untrusted-text escaping, Markdown regression, endpoint headers/404/
  no-side-effects/path safety).
- `pytest tests -q` — **193 passed**, 0 failed.
- `cd frontend && npm test -- --run` — **92 passed** (incl. 7 new
  `reportPdf.test.ts` cases).
- `cd frontend && npm run build` — clean (`tsc -b && vite build`).
- Manual smoke: offline audit of the `flawed` demo produced an 8-page
  valid PDF containing cover, status, map (UTM zone label), findings and
  "Page X of Y" footers.

## Notes / limitations

- PDF is generated on demand per request; very large runs may take a few
  seconds but no audit work is triggered.
- The map is a vector overview (no basemap tiles, per spec); observation
  markers appear only in the explicitly opted-in export.
- Docker image not rebuilt in this session; `reportlab` installs via
  `requirements.txt` on next build. An earlier `fonts-dejavu-core` apt
  layer was removed after deb.debian.org proved unreachable during
  `docker compose build`; bundled Vera fonts cover the same Unicode
  needs.

# Feature 7 — Audit Overview Dashboard + Guided Demonstration Mode (2026-12-25)

## What was built

### Backend

- `fieldproof/dashboard.py` (new): `build_dashboard()` aggregates every
  project folder, its audit runs/jobs, findings, claims, verdicts, human
  reviews and evidence requests into one read-only payload
  (`generated_at`, `summary`, `projects`, `recent_runs`). Overall
  finding/severity/review totals use only each project's **latest
  completed** audit — historical runs never double-count — while all runs
  still appear in recent activity. Malformed `project.json` files are
  tolerated per-project.
- `fieldproof/api.py`:
  - `GET /dashboard` (read-only; no jobs, no model calls).
  - `_persist()` now preserves `created_at` across status updates and
    stamps `updated_at` / `finished_at` on job records.
  - `GET /demo/scenarios` — static catalogue of the eight scenarios.
  - `POST /demo/projects` — provisions a synthetic demo project only;
    never starts an audit.
- `demo/make_demo.py`, `demo/make_scenarios.py`: generators accept an
  optional `root` so they can write into an isolated staging directory
  (default behaviour unchanged for CLI use).
- `demo/provision.py` (new): allowlisted scenario provisioning. Generates
  the fixture in a `TemporaryDirectory`, copies it to a unique
  `demo_<scenario>_<suffix>` folder under `config.PROJECTS`, excludes the
  generator `manifest.json`, stamps `fieldproof_demo`, `demo_scenario`,
  `data_classification="synthetic"`, `demo_version`, `demo_created_at`.
  Never overwrites existing projects; request carries no paths.
- `Dockerfile.backend`: added `COPY demo ./demo` so provisioning works in
  the container.

### Frontend

- `pages/Overview.tsx` (new, now the `/` landing page): refresh button,
  six metric cards, project grid, severity distribution (CSS bars) and
  recent audit activity; loading/error/empty states.
- `components/dashboard/`: `MetricCard`, `ProjectCard` (DEMO badge,
  latest audit status/decision/severity, opens project via
  `useSelection`), `SeverityOverview`, `RecentAuditActivity`.
- `pages/DemoMode.tsx` (new, `/demo`): eight scenario cards, synthetic-data
  disclosure, offline/live recommendation per scenario (live required
  note for `inject`), guided seven-step walkthrough.
- `components/demo/`: `ScenarioCard`, `DemoStepper`.
- `api/demoUtils.ts`: `fp_demo_session` localStorage persistence
  (versioned schema, malformed-data recovery, no secrets), step
  definitions and completion rules — readiness completion stores the
  manifest SHA and is invalidated when evidence changes; review/report
  completion reads real backend records where possible.
- `api/dashboardUtils.ts`: severity ordering/totals, recency sorting,
  metric card model, formatting helpers.
- `api/client.ts`: `DashboardData`/`DashboardRun`/`DashboardProject`,
  `DemoScenario`/`DemoProjectResult`, `api.dashboard()`,
  `api.demoScenarios()`, `api.createDemoProject()`.
- `api/selection.tsx`: exposes `projectsLoaded`.
- `App.tsx`: `/` → Overview, `/projects` → Projects, `/demo` → DemoMode.
- `Sidebar.tsx`: Overview / Projects / Guided demo entries.
- `styles.css`: dashboard metric/project/severity styles and demo
  stepper/scenario styles.

## Verification

- `pytest tests/test_dashboard_api.py tests/test_demo_api.py -q` —
  **27 passed** (empty dashboard, no-run projects, completed/awaiting/
  failed audits, latest-run-only aggregation, severity/pending-review/
  open-request counts, demo markers, malformed metadata, read-only
  behaviour, ordering; scenario catalogue, all 8 provisions, unique
  folders, invalid-scenario rejection, manifest exclusion, p-1 and
  packaged-fixture preservation, no auto-audit, dashboard visibility).
- `pytest tests -q` — **220 passed**, 0 failed.
- `cd frontend && npm test -- --run` — **115 passed** (incl. 10 new
  `dashboardUtils` + 13 new `demoUtils` cases).
- `cd frontend && npm run build` — clean (`tsc -b && vite build`).
- Manual smoke: `provision_demo_project("flawed")` produced
  `demo_flawed_be919a17` (8 evidence files, manifest excluded, demo
  markers stamped); `build_dashboard()` returned correct summary.

## Notes / limitations

- Docker backend image rebuilt and verified: `GET /healthz` → ok;
  `GET /dashboard` → real aggregation (p-1: 9 audits); `GET
  /demo/scenarios` → 8 scenarios; `POST /demo/projects
  {"scenario":"flawed"}` → `demo_flawed_6d067193` provisioned inside the
  container and surfaced on the dashboard with `is_demo: true`.
- Dashboard `recent_runs` is capped at 25 entries.
- Demo progress is per-browser (`localStorage`); step completion for
  map/report steps is visit-based by design, review/report completion
  also reads real backend state.
- Live-mode demonstration of `inject` still consumes Gemini quota; the
  UI states this explicitly.

## 15. Production auth, RBAC & deployment hardening — verification (2026-12-25)

Covers commit `09b4217` ("Add production auth, sessions, RBAC, and
deployment hardening"), which implemented the remaining agent-side items
from the pre-UI-testing development plan: `fieldproof/auth/` (Argon2
users, signed revocable sessions, permissions, credential verification),
fail-closed `FIELDPROOF_ENV=production` config validation, `/readyz`,
WAL-mode store with backup/restore, atomic audit reservation with
idempotency keys, separation-of-duties approval controls, authenticated
review attribution, the immutable evidence-source endpoint
(`GET /runs/{id}/source/{path}`), rule titles + glossary, report
provenance fields, and the golden-path demo preflight/reset/correct
endpoints. Manual items (real secrets, accounts, credential sign-off,
DNS/domain, restore drills) are tracked in `MANUAL_STEPS.md`.

### Verification on this machine (offline — no live Gemini calls)

| Check | Command | Result |
|---|---|---|
| Backend suite | `.venv/bin/python -m pytest tests -x -q` | **277 passed**, 0 failed (~44s; was 220) |
| Frontend suite | `npm test -- --run` | **138 passed**, 0 failed (16 files) |
| Frontend build | `npm run build` (`tsc -b && vite build`) | clean — `dist/` bundle 479.44 kB |

### Coverage spot-checks (code inspection)

- `fieldproof/api.py`: `/readyz` readiness probe (DB access + writability
  probe record, project/output dirs, config); auth public-path allowlist;
  `Idempotency-Key` handling on audit start; per-project active-job
  reservation; separation-of-duties check on approval (starter cannot
  approve own audit absent a recorded exception); `GET
  /runs/{run_id}/source/{file_path:path}` serving from the immutable
  evidence snapshot with manifest/hash validation; `/demo/preflight`,
  `/demo/projects/{p}/reset` (synthetic-only), `/demo/projects/{p}/correct`.
- `fieldproof/store.py`: WAL mode, explicit transactions, schema
  versioning, SQLite backup API routine.
- `fieldproof/auth/`: `users.py` (Argon2 hashing, roles, status,
  credential fields), `sessions.py` (signed expiring tokens),
  `permissions.py` (`ROLE_PERMISSIONS` matrix enforced server-side),
  `credentials.py` (verification workflow), `authentication.py`.
- Frontend `api/client.ts`: `login`/`loginUser`/`logout`/`me`/user-admin/
  credential endpoints; review payloads no longer carry self-asserted
  reviewer identity.

### Still pending (manual — see MANUAL_STEPS.md)

- Real `FIELDPROOF_API_KEY` / `FIELDPROOF_TOKEN_SECRET` generation and
  `.env` population; `FIELDPROOF_ENV=production` deploy decision.
- User account creation and at least one reviewer credential actually
  verified by a human administrator.
- Backup scheduling and a real restore drill.
- Live Gemini golden-path rehearsal (quota-dependent).
- Ecologist sign-off on `rules.yaml` (`verification_status: unverified`
  intentionally retained).

## 16. Release-hardening sprint — verification (2026-12-26)

Covers the 12-hour release sprint: complete backend RBAC, sensitive
coordinate protection, authenticated human oversight, agent-failure
surfacing, golden-path preflight checklist, methodology status display,
and a verified backup/restore drill.

### Backend authorization (Phase 1)

- Every protected route in `fieldproof/api.py` now calls
  `_require(request, <permission>)` — projects CRUD/uploads, audit
  start/status/map/trace/findings/claims/actions, approval, re-audit,
  compare, report/PDF/ZIP, finding reviews, evidence requests, demo
  provisioning/reset/correct.
- `fieldproof/auth/permissions.py`: added `evidence.export`,
  `evidence.precise_locations`, and a `developer` role (union of all
  permissions) used only for the anonymous development identity.
- `fieldproof/auth/authentication.py`: `require_permission` now enforces
  the permission set for ALL identity types; the shared API-key service
  identity is restricted to `SERVICE_PERMISSIONS` (administrator set
  minus `users.*`, `findings.review`, `audits.approve`) — a service key
  can never approve an audit or review findings.
- New `tests/test_authorization_matrix.py`: role × endpoint matrix —
  read-only auditor cannot start audits or upload; project manager
  cannot approve; unverified ecologist cannot review; verified ecologist
  can; service identity cannot approve; anonymous production rejected.

### Sensitive ecological data (Phase 2)

- New `fieldproof/geo_privacy.py`: `evidence.precise_locations` gating,
  ~1 km coordinate coarsening for map/trace/report payloads, and
  coordinate-bearing source-file detection.
- `GET /runs/{id}/map`, `/trace`, `/report`, `/report.pdf` coarsen
  observation coordinates for callers without the permission;
  `include_precise_observation_locations=true` on the PDF endpoint is
  403 without it.
- `GET /runs/{id}/source/{path}` refuses coordinate-bearing files
  (CSV/GeoJSON/GPX-like text, JSON with coordinate keys) with 403 for
  callers lacking the permission; ordinary evidence unaffected.
- `GET /runs/{id}/evidence.zip` requires `evidence.export` AND
  `evidence.precise_locations`; ZIP carries
  `FIELDPROOF_EVIDENCE_MANIFEST.json` with per-file SHA-256 hashes.
- Sensitive-access events (`coordinate_source_access`,
  `coordinate_source_denied`, `evidence_zip_export`) are recorded via
  `_audit_sensitive_access`.
- New `tests/test_sensitive_locations.py`: read-only auditor gets
  coarsened map coordinates, 403 on precise PDF flag, 403 on
  coordinate-bearing source files, 403 on evidence ZIP.

### Authenticated human oversight (Phase 3)

- New `ReviewerIdentity.tsx` shows the signed-in user's name, role and
  credential-verification status; editable reviewer-name and
  self-declared-role inputs removed for session users in
  `ReviewWorkbench`, `Approval`, `EvidenceRequestForm`,
  `EvidenceRequestList`, `RemediationProgressForm`. Service/dev sessions
  still supply a reviewer name (backend requires it for non-user
  identities) and the UI labels it as such.
- Approval endpoint now requires `audits.approve`, verified credentials
  for credential-gated roles, the acknowledgement flag, separation of
  duties (starter ≠ approver unless `FIELDPROOF_ALLOW_SELF_APPROVAL=1`),
  and duplicate-approval prevention — all enforced server-side.

### Agent reliability (Phase 4)

- `FIELDPROOF_AGENT_MIN_INTERVAL` default raised 0 → 6 s (safe pacing for
  quota-limited Gemini); retries (6) and timeout (300 s) already existed.
  `.env.example` documents all three.
- `/runs/{id}` snapshot now includes `agent_errors`; `AgentProgress`
  renders per-agent failures, distinguishes quota/rate-limit errors,
  and warns that the assessment is incomplete — failed stages cannot
  masquerade as a clean audit. Agent errors were already preserved in
  the PDF/Markdown reports.

### Golden-path demo (Phase 5)

- `GET /demo/preflight` now returns a `checklist` object: backend_ready,
  model_provider (missing key reported as offline scripted fallback,
  never silent), golden_scenario, evidence_readiness (probes a real
  demo project's readiness), demo_accounts (verified reviewer +
  manager/administrator presence, or dev-mode explanation),
  report_export (reportlab probe). `DemoMode.tsx` renders it.
- Separation of duties for the demo is enforced by the existing
  approval check — project manager starts, verified ecologist approves.

### Professional usability (Phase 6)

- New `GET /methodology` endpoint returns rulebook scope
  (NBW · England · BCT 4th ed. amended 2024-03-25),
  `verification_status: pending_ecologist_review`, and the assessment
  limitation text.
- New `MethodologyStatus` component mounted on Overview and
  ProjectOverview; PDF/Markdown reports already carry the same status
  and limitation.

### Deployment & recovery (Phase 7)

- `scripts/backup.sh` run for real: backup written to
  `/tmp/fp-backups-test/fieldproof-backup-20261226T050550Z`
  (fieldproof.db + adk_sessions.db + projects + runs).
- Restore drill into `/tmp/fp-restore-check`: `PRAGMA integrity_check`
  = ok; per-kind row counts identical to live DB (findings 935,
  claims 593, reviews 186, agent_errors 7, users 3, …).
- `MANUAL_STEPS.md` §1.2 reversed the declined backup decision —
  backups now REQUIRED before real client evidence; §2.1 updated to
  reflect the implemented coordinate policy.
- `ops/DEPLOY.md`/`render.yaml` already cover persistent disk, exact
  CORS origin, Auth0, secrets, `/readyz`, single worker.

### Verification on this machine (2026-12-26)

| Check | Command | Result |
|---|---|---|
| Python compile | `.venv/bin/python -m compileall -q fieldproof demo tests scripts` | clean |
| Backend suite | `.venv/bin/python -m pytest tests -q` | **311 passed**, 0 failed (~66s) |
| Frontend suite | `npm test -- --run` | **180 passed**, 0 failed (26 files) |
| Frontend build | `npm run build` (`tsc -b && vite build`) | clean — `dist/` 799.97 kB JS |
| Backup | `bash scripts/backup.sh /tmp/fp-backups-test` | ok (4 entries) |
| Restore drill | `store.restore_db` → scratch dir | integrity_check ok, counts identical |

Note: two frontend tests flaked once under parallel load (5 s
userEvent timeouts) and passed on isolated and full-suite re-runs.

### Still pending (manual — see MANUAL_STEPS.md)

- Real `FIELDPROOF_API_KEY` / `FIELDPROOF_TOKEN_SECRET` in production;
  `FIELDPROOF_ENV=production` deploy.
- The four role accounts (administrator, project_manager,
  ecologist_reviewer, read_only_auditor) and actual credential
  verification by an administrator — `scripts/manage_user.py` /
  `/auth/users`.
- Off-box backup destination + schedule (script verified; schedule is
  dashboard/cron work).
- Live Gemini golden-path rehearsal (quota-dependent; pacing defaults
  now safe for low-quota keys).
- Ecologist sign-off on `rules.yaml` — `verification_status` remains
  `pending_ecologist_review` by design.

## 17. Agent Execution Observatory — verification (2026-12-26)

Scope: the append-only execution observability stream
(`fieldproof/observability.py`), its workflow/agent/tool instrumentation,
the read-only `GET /runs/{run_id}/execution` API, the Observatory UI in
Audit Execution, and the Review Workbench human-decision events.

### Implementation verified

- All eight agents instrumented (intake, coverage, timing, methodology,
  integrity, claim_auditor, reviewer, remediation) with per-attempt,
  retry, success, failure and skipped events.
- Read-only ADK tools wrapped with duration/success/failure recording.
- Four deterministic check branches emit `deterministic_check_result`.
- Claim assessments (`claim_assessed`), adversarial decisions
  (`review_decision`), remediation plans, human approval request/record,
  workflow handoffs, and per-rule `guardrail_intervention` events.
- Human workbench actions emit `human_finding_decision`,
  `human_evidence_requested`, `human_evidence_request_fulfilled` and
  `human_remediation_progress`.
- Every workflow node is guarded so unexpected exceptions close the open
  stage (`stage_failed`) and the run (`workflow_failed`) — no dangling
  `stage_started`.
- Observatory UI: metrics, workflow/stage grid, handoffs, agents, tools,
  chronological event timeline, All/Failures/Retries/Incomplete filters,
  and JSON export.

### Verification on this machine (2026-12-26)

| Check | Command | Result |
|---|---|---|
| Python compile | `.venv/bin/python -m compileall -q fieldproof tests scripts` | clean |
| Backend suite (local) | `.venv/bin/python -m pytest tests -q` | **361 passed**, 0 failed (~54s) |
| Backend suite (Docker) | `docker compose exec backend python -m pytest tests/test_execution_api.py tests/test_fieldproof.py -q` | **22 passed** |
| Frontend suite | `npm test -- --run` | **183 passed**, 0 failed (27 files) |
| Frontend build | `npm run build` (`tsc -b && vite build`) | clean |
| Offline audit | API `POST /projects/demo_flawed_6d067193/runs?offline=true` (run `fc406933`) | 177 events; 8/8 agents success; 16 handoffs; paused at human approval as designed |
| Live Gemini audit | API `POST /projects/demo_flawed_3137e3af/runs` (run `6186e958`, internal `f9c98f12`) | 195 events; 4 check agents correctly `skipped`; 2 real retries (`agent_attempt_failed` timeout → `agent_retry` → success); **37/37 tool calls parented to the correct agent operation**; 12 handoffs; `claim_assessed`/`review_decision`/`deterministic_check_result` present; paused at approval |

### Acceptance checklist

- [x] All eight agents appear, including correctly skipped ones
- [x] Every attempt and retry individually visible
- [x] All registered agent tool calls appear (live run: 37 calls)
- [x] Tools link to the correct parent agent in a live audit (37/37)
- [x] Deterministic checks appear with their results
- [x] Guardrail interventions identify rule and verdict change (unit-tested)
- [x] Adversarial decisions and claim revisions appear
- [x] Human finding decisions, evidence requests/fulfilment and remediation progress appear (unit-tested end-to-end through the API)
- [x] Every handoff visible
- [x] Unexpected failures recorded (`stage_failed`/`workflow_failed`, unit-tested)
- [x] Failure/retry/incomplete filters work (frontend-tested)
- [x] JSON export preserves execution history (`GET /runs/{id}/execution` + UI export)
- [x] Backend tests, frontend tests and production build pass

## Claim Deliberation and Evidence Lineage — implementation added after the reported test baseline

The claim-deliberation workstream adds append-only claim assessment revisions, separate adversarial-review events, deterministic guardrail summaries, claim-to-finding association, and a permission-filtered claim history API/UI. The details and storage model are documented in `docs/CLAIM_DELIBERATION.md`.

New tests added after the previously reported backend/frontend totals:

- `tests/test_claim_deliberation.py`
- `frontend/src/components/ClaimDeliberation.test.tsx`

**Verification status:** these new tests are not included in the historical counts above. Python `compileall` succeeded during patch preparation. Backend pytest collection could not be completed in the patch-preparation environment because `google.adk` was not installed (`ModuleNotFoundError: google.adk`). Frontend dependencies were not installed in that environment, so frontend tests and `npm run build` were not independently executed. Run the new tests and full suites in the fully provisioned local project before marking this workstream accepted.


## Agent Reliability Lab implementation

Added `fieldproof/reliability.py`, a local-only `scripts/agent_failure_lab.py`,
provider failure classification, per-run circuit breaking, deterministic fault
injection, run-quality assessment and safe-degradation reporting. Added
`tests/test_agent_reliability.py` for short-window 429 recovery, 5xx recovery,
timeouts, malformed output, daily quota, billing and authentication failures,
repeated transient failures, tool failures, bounded retry delays, unexpected
workflow-stage failures and refusal to approve a degraded run. The execution
panel also displays classified error categories, skipped agents and stage
failures from the actual event stream.

The local fault simulator uses the scripted `OfflineModel` for non-injected
responses; it validates software behaviour, not live Gemini or ecological
accuracy.

### Local acceptance verification (completed)

Run in the fully provisioned local environment on 2026-12-26:

- `pytest tests/test_agent_reliability.py` — **31 passed** (local `.venv` and
  inside the backend container).
- `pytest tests/test_agent_reliability.py tests/test_reliability_api.py`
  inside the backend container — **55 passed**.
- Full backend suite `pytest tests -q` — **403 passed**.
- Frontend `npm test -- --run` — **190 passed** (28 files);
  `npm run build` — succeeded.
- `docker compose down` + `up -d --build` — both containers healthy.
- All eight fault-lab scenarios executed via
  `docker compose exec backend python scripts/agent_failure_lab.py --scenario ...`:
  - `rate_limit_recovery`, `service_unavailable_recovery`, `timeout_recovery`:
    circuit stays `closed`, bounded retries recorded, deterministic checks ran.
  - `malformed_output`: `invalid_output` failure, no provider-circuit impact,
    run `partial`.
  - `daily_quota_exhausted`, `billing_failure`, `authentication_failure`:
    circuit `open` on first terminal failure, remaining agents skipped,
    deterministic checks still ran, run `partial`.
  - `repeated_transient_circuit_open`: circuit opens at the configured
    threshold, run `partial`.
- Degraded-run approval block verified by
  `test_degraded_run_cannot_be_approved`: approval is auto-rejected and the
  report carries `INCOMPLETE EXECUTION` / `SAFE DEGRADATION` markers.

### Patch-preparation verification for Agent Reliability Lab

- Python `compileall` over `fieldproof/`, `demo/`, `scripts/` and `tests/`: passed.
- Direct classifier smoke checks for rate limits, 5xx, timeout, daily quota,
  billing, authentication and malformed output: passed.
- Direct provider-circuit threshold smoke check: passed.
- TypeScript/TSX transpile syntax check for the modified API types,
  Observatory component and component tests: passed.
- Backend pytest collection: blocked in the patch-preparation environment by
  `ModuleNotFoundError: No module named 'google.adk'` from `tests/conftest.py`.
- Full frontend Vitest suite and Vite production build: not run; frontend
  dependencies are not installed in this environment.
- Docker integration and full offline failure-lab scenarios: not run here.

These checks do not replace running the project test suite in the local
fully provisioned environment.

Additional reliability hardening in the final patch:

- Recognises compact Google quota metric names (`...PerMinute...` versus
  `...PerDay...`) and short `retryDelay` hints, so a short-window 429 is not
  incorrectly treated as exhausted daily quota.
- Opens the circuit rather than retrying earlier than a provider-requested
  wait longer than 120 seconds.
- Recomputes run quality from the current event/store state on each
  Observatory read, rather than trusting the initial `in_progress` snapshot.
- Counts skipped agents separately from failed agent operations.
- Treats unexpected `stage_failed` / `workflow_failed` events as degraded
  execution and exposes those counts in the Observatory and reports.
- The repeated-transient fault scenario follows the configured circuit
  threshold rather than hardcoding three attempts.
- Malformed structured output remains recorded as an agent failure but does
  not inflate the provider circuit-breaker's provider-health failure counter
  or open the circuit; covered by a dedicated regression assertion.

## Reproducible Evaluation and Benchmark Harness — implementation added (verification pending in full application environment)

Added `evaluation/harness.py`, `evaluation/invariants.yaml`, the `evaluate.py`
CLI and `docs/EVALUATION.md`. The default suite covers the eight core synthetic
scenarios (`clean`, `flawed`, `intake`, `contra`, `absence`, `overclaim`,
`method`, `inject`); `--scenarios all` additionally includes the corrected
positive-control fixture.

The harness creates temporary synthetic project folders and a temporary
SQLite store for each invocation, hashes all evidence inputs, never mutates
existing user/demo projects, and does not inject human approval. It writes
machine-readable JSON and a Markdown report containing environment/build
metadata, fixture hashes, per-run outcomes, explicit software invariants,
retry/tool/provider metrics and repeated-run verdict consistency.

Expected deterministic-rule precision/recall is calculated only for fixtures
with explicit `expected_rules` labels. The advanced fixtures without labelled
rule ground truth are not assigned invented precision/recall. The old
single-agent heuristic agreement metric was removed because it is not ground
truth. Offline mode is explicitly labelled as scripted plumbing evaluation;
no ecological scientific-accuracy claim is made.

### Patch-preparation verification

- `python -m py_compile evaluation/harness.py evaluate.py tests/test_evaluation_harness.py`: passed.
- Standalone harness tests, run without the application's global
  `tests/conftest.py`: **16 passed**. This covered invariant scoring, citation
  validity, supported-claim evidence, absolute-absence constraints,
  deterministic check accounting, expected-rule metrics, clean positive
  control, prompt-injection human gate, input hashing, all nine fixture
  generators, verdict consistency, CLI arguments, report limitations and
  temporary workspace isolation.
- `python evaluate.py --help`: checked separately.
- Full application pytest collection and actual ADK audit executions were not
  run in this patch-preparation environment because the pinned `google.adk`
  dependency is not installed. The full eight-scenario offline and live suites
  must be run in the local fully provisioned application environment before
  accepting Workstream 4.

## 18. Rulebook verification integration, tenancy, backups & readiness — verification (2026-12-30)

Integration pass connecting professional rulebook verification to the
audit lifecycle, plus tenancy, backup-integrity, scheduling, Auth0 and
reference-data readiness work.

### Backend changes verified

- `fieldproof/surveys/rulebooks.py` — central `rulebook_path()` resolver;
  per-module rulebook loading unchanged.
- `fieldproof/surveys/verification.py` — sign-off sidecars now persist in
  `FIELDPROOF_RULEBOOK_SIGNOFF_DIR` (`<output>/rulebook_signoffs/`) so they
  survive deployments; `load_signoff` fails safe on missing/corrupt files;
  added `verification_summary()`, `write_signoff()`,
  `build_rulebook_snapshot()` and `capture_run_snapshot()`.
- `fieldproof/api.py` — `/methodology` reports sidecar-backed verification
  (`verification`, `verification_status`, `professionally_verified`);
  new admin-only `POST /rulebooks/{module_id}/verification` (server-side
  SHA-256, `recorded_by` from session, YAML must already declare
  `meta.verification_status: verified`) and
  `GET /rulebooks/{module_id}/verification`; run creation snapshots the
  rulebook into `meta.rulebook_snapshot`; `submit_approval` refuses
  `approve` with 409 `RULEBOOK_NOT_VERIFIED` when
  `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL=1` (reject never
  gated); `/readyz` gains a `reference_data` check when
  `FIELDPROOF_REQUIRE_REFERENCE_DATA=1`; lifespan starts the optional
  backup scheduler and fails fast on missing S3 config.
- `fieldproof/cli.py` — every audit (API, CLI, evaluation harness)
  captures the rulebook snapshot at run creation.
- `fieldproof/report.py` / `pdf_report.py` — reports render from the run
  snapshot; missing snapshots report `not_snapshotted` with a visible
  "METHODOLOGY NOT PROFESSIONALLY VERIFIED" warning; PDF lists reviewer,
  registration, sign-off date, decision, SHA-256 and problems.
- `fieldproof/auth/permissions.py` + `authentication.py` — new
  `rulebooks.verify` permission (administrator only, excluded from the
  shared service identity).
- `fieldproof/tenancy/access.py` — non-user identities are unrestricted
  only while `FIELDPROOF_ENFORCE_TENANCY` is off; with enforcement on the
  service API key must hold workspace membership.
- `fieldproof/auth/auth0.py` — accepts namespaced
  `https://fieldproof/email` and `https://fieldproof/name` claims;
  missing email now rejected.
- `scripts/backup_offsite.py` — remote verification now streams the S3
  object and compares actual SHA-256 + byte count, not just HEAD size.
- `scripts/backup_scheduler.py` (new) — in-process scheduled backups:
  immediate first run, `last_success_at` persistence, retry-after-failure,
  clean shutdown cancel, ≥1 h interval enforced.
- `render.yaml` — added `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL=1`,
  backup scheduler env vars (6 h interval), commented
  `FIELDPROOF_REQUIRE_REFERENCE_DATA` / `FIELDPROOF_ENFORCE_TENANCY`.
- `ops/AUTH0.md` — Post Login Action now documents the required
  `https://fieldproof/email_verified`, `email` and `name` claims.

### Tests executed (this environment, `.venv` Python 3.13)

- `python -m compileall -q fieldproof scripts evaluation tests` — clean.
- `pytest tests` — **614 passed** (includes new
  `tests/test_rulebook_audit_integration.py` 12,
  `tests/test_backup_scheduler.py` 8, `tests/test_reference_readiness.py` 4,
  extended tenancy/auth0/backup-offsite suites).
- `pytest tests/surveys` — 26 passed.
- Frontend `npm test -- --run` — **196 passed (29 files)**;
  `npm run build` — clean (vite production build).

### Live evaluation (real Gemini provider)

- `evaluate.py --scenarios clean --live --iterations 1` → run `6b00e166`:
  **CLEAN-001 passed** — 0 deterministic findings; all four deterministic
  checks `ran`; 8/8 applicable invariants passed. The run was marked
  degraded by a transient provider 429 (circuit opened once, recovered);
  3 AI/claim-audit findings remain visible for human assessment by design.
  Root cause of the earlier CLEAN-001 report: provider-rate-limit
  degradation plus AI-origin findings, not a deterministic rule defect —
  no evaluator or threshold changes were made.
- `evaluate.py --scenarios flawed,absence,inject --live --iterations 1`
  → `acceptance-results/final-live/`: 29/29 applicable invariants passed,
  0 failed. `flawed` (13 findings) and `absence` (10) reached human review
  marked degraded by transient free-tier Gemini 429s; `inject` paused at
  human review as designed (no approval injected). Evidence:
  `fieldproof_evaluation_live_gemini_20261230T035606318691Z.json`.

### Remaining manual/external actions

- Qualified ecologist reviews the deployed rulebook and signs the review
  document; administrator then sets `meta.verification_status: verified`
  and records the sign-off via the new endpoint. Do NOT mark verified
  without the real review.
- Auth0 tenant/SPA/API/Post Login Action setup per `ops/AUTH0.md`; set
  `FIELDPROOF_AUTH0_*` on Render.
- S3 bucket credentials + bucket versioning/encryption/lifecycle;
  verify a restore drill.
- Import + validate the reference DB on `/data` before enabling
  `FIELDPROOF_REQUIRE_REFERENCE_DATA`.
- Workspace provisioning before enabling `FIELDPROOF_ENFORCE_TENANCY`
  (single-consultancy deployments should leave it off).

## 19. Final review corrections — verification (2026-12-30)

Baseline: `main` @ `6fec3286ccef98d24a29af9ef80f652b933f5288`
(see `release/BASELINE.md`). Corrections applied on top of that commit;
no features rebuilt or refactored.

### Changes

- `.gitignore` — now excludes `.env` / `.env.*` at any depth
  (`.env.example` preserved), private keys (`*.pem`, `*.key`, `*.p12`,
  `*.pfx`), SQLite files (`*.db`, `*.sqlite`, `*.sqlite3`, `*.db-wal`,
  `*.db-shm`), `backups/` and `local-backups/`.
- `frontend/.dockerignore` (new/extended) — keeps `node_modules`,
  `dist`, env files, keys, databases, backups and logs out of the
  frontend Docker build context.
- `scripts/backup_scheduler.py` — `_quarantine()` now raises
  `RuntimeError` when a corrupt state file cannot be renamed aside;
  `read_state()` can no longer return `{}` and let scheduling continue
  as if no state existed. The scheduler loop treats it as a failed
  cycle (logged, retried) and never runs a backup on unreadable state.
- `fieldproof/store.py` — `backup_reference_data()` raises
  `RuntimeError` when `FIELDPROOF_REQUIRE_REFERENCE_DATA=1` and the
  reference DB is missing; optional local-dev behaviour unchanged.
- `scripts/verify_backup.py` — `verify()` reports a problem when
  `reference_data/` is absent and `FIELDPROOF_REQUIRE_REFERENCE_DATA=1`;
  optional mode still accepts snapshots without it.
- `tests/test_backup_scheduler.py` — new regression test simulating a
  failed `Path.replace()` during quarantine.
- `tests/test_backup_reference_data.py` — four new tests covering
  required/optional reference-data backup, verification and restore.
- `ops/AUTH0.md` + `render.yaml` — corrected: Auth0 is optional for
  local development but mandatory under the current production Render
  configuration (`FIELDPROOF_REQUIRE_AUTH0=1`); self-registration is
  disabled in production and password/API-key login is not the
  production fallback.
- `.github/workflows/ci.yml` — push triggers now include `release/**`.
- `release/BASELINE.md` — records the real branch and commit hash.

### Tests executed (this environment, `.venv` Python 3.13)

- `python -m compileall -q fieldproof scripts evaluation tests` — clean.
- `pytest tests -q` — **629 passed** (624 prior + 5 new regression tests).
- Frontend `npm test` (vitest run) — **196 passed (29 files)**.
- Frontend `npm run build` — clean production build.
- `docker build -f Dockerfile.backend` — success (`fieldproof-backend:verify`).
- `docker build` in `frontend/` — success (`fieldproof-web:verify`);
  build context correctly excluded `node_modules`/`dist`/env files.
- `gitleaks git --redact .` — 70 commits scanned, **no leaks found**.

### Notes

- An earlier full-suite run failed with mass `OSError: could not create
  …` because the boot volume was temporarily 100% full; after space was
  freed the identical suite passed 629/629. Not a code defect.
- Docker verification images (`fieldproof-backend:verify`,
  `fieldproof-web:verify`) are local-only and can be removed with
  `docker rmi`.

### Remaining manual/external actions (unchanged)

- Auth0 tenant/SPA/API/Post Login Action setup per `ops/AUTH0.md`;
  set `FIELDPROOF_AUTH0_*` on Render (required — `FIELDPROOF_REQUIRE_AUTH0=1`).
- S3 bucket credentials + bucket versioning/encryption/lifecycle;
  verify a restore drill.
- Import + validate the reference DB on `/data` before enabling
  `FIELDPROOF_REQUIRE_REFERENCE_DATA`.
- Workspace provisioning before enabling `FIELDPROOF_ENFORCE_TENANCY`.
- Qualified ecologist sign-off on the deployed rulebook; licence
  decision; publication approval. Do NOT mark verified without the
  real review.
