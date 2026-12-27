# FieldProof Excellence Acceptance Pack

**Version:** 1.0  
**Prepared:** 27 December 2026  
**Target:** local-only FieldProof build, synthetic data only

This pack upgrades the original five-page test guide into a repeatable acceptance programme for the current FieldProof codebase. It includes the original Oakridge Meadow clean/flawed datasets, additional malformed and privacy fixtures, local Docker/security/live-Gemini probes, a scored acceptance matrix, defect log, and a professional ecologist sign-off form.

> **Important:** The word *Excellent* is the target rating, not a pre-filled result. Each rating must be earned by recorded evidence. Professional ecological validation cannot be produced by a software test or by this pack. A suitably qualified independent ecologist must complete the sign-off form.

## What is included

- `test-inputs/good/`: seven-file clean positive control.
- `test-inputs/flawed/`: seven-file dataset with seeded evidence, timing, weather and claim defects.
- `test-inputs/edge-cases/`: malformed timestamps/GeoJSON, empty CSV and compound absolute-absence wording.
- `test-inputs/security/`: unsupported extension and safe instructions for duplicate, path traversal, XSS and oversize-upload tests.
- `test-inputs/privacy/`: synthetic PDF, DOCX, GPX, KML, KMZ and JPEG examples, including a JPEG with GPS EXIF.
- `scripts/verify_test_inputs.py`: checks the clean/flawed fixtures and confirms seeded defects.
- `scripts/docker_acceptance.sh`: checks Docker/Nginx, local ports, health, readiness, auth configuration, Tesseract and backend compilation.
- `scripts/security_probe.py`: non-destructive role/authorization smoke tests using interactive password prompts.
- `scripts/generate_oversize_fixture.py`: creates a sparse file just above the configured upload limit.
- `scripts/live_gemini_acceptance.sh`: serial live Gemini evaluation with 12-second pacing.
- `forms/ECOLOGIST_SIGNOFF_FORM.md`: independent rulebook and ecological validation record.
- `EXCELLENCE_SCORECARD.csv`: acceptance scorecard; actual results start as `Not run`.
- `DEFECT_LOG.csv`: known issues and required disposition.
- `patches/fieldproof-excellence-hardening.patch`: recommended hardening patch for the current `fieldproof-main(10).zip` baseline.

## 1. Apply the hardening patch first

The patch addresses issues found in the original testing guide:

1. Compound absolute-absence claim detection.
2. Evidence Files page not reloading the file inventory after page/project selection.
3. Public self-registration disabled by default.
4. Dedicated per-IP login throttling.
5. Session revocation after role change or account suspension/disable.
6. Markdown export UI gated by `reports.export`.

From the root of the current `fieldproof-main(10)` checkout:

```bash
git apply --check patches/fieldproof-excellence-hardening.patch
git apply patches/fieldproof-excellence-hardening.patch
```

Or use the standalone patch delivered with this pack. Review the diff before applying. Back up your working tree and `.env`. Do not use `docker compose down -v`.

The app remains a **single shared local workspace**. This patch does not add project-membership isolation or multi-tenant SaaS boundaries. Do not present it as multi-tenant isolation.

## 2. Validate the test inputs

From the extracted pack root:

```bash
python3 scripts/verify_test_inputs.py
```

It should report the good dataset contains valid references and in-boundary observations, and the flawed dataset contains the expected SV-99 reference, missing SV-2 end-weather values, out-of-boundary OBS-3 and OBS-99/absolute-absence wording.

## 3. Start the local app

From your FieldProof source directory:

```bash
docker compose up -d --build
```

Open `http://localhost:8080`.

Run Docker acceptance from the source root, not this pack root, because it inspects `docker-compose.yml`:

```bash
bash /path/to/FieldProof_Excellence_Test_Pack/scripts/docker_acceptance.sh
```

## 4. Run the clean and flawed file-upload controls

Create two separate projects. Use the same project metadata for both:

| Field | Value |
|---|---|
| Name | `Oakridge Meadow - good` and `Oakridge Meadow - flawed` |
| Latitude | `52.0` |
| Longitude | `-1.5` |
| Assessment date | `2026-12-21` (fixed fixture test date) |
| Jurisdiction | England |
| Survey type | NBW |
| Timezone | Europe/London |
| Required seasons | spring, summer, autumn |
| Data classification | synthetic |

For the good project, upload exactly these seven files from `test-inputs/good/`:

`boundary.geojson`, `habitats.geojson`, `observations.csv`, `planned_route.geojson`, `report.md`, `survey_tracks.geojson`, `surveys.csv`.

For the flawed project, upload the seven same-named files from `test-inputs/flawed/`. Keep the projects separate; never upload the flawed pack over the good project.

Do not upload `unsupported.xyz`, the `privacy/` fixtures or the `edge-cases/` fixtures as part of the seven-file survey dataset.

### Expected reference behaviour

These are the expected results recorded in the original guide under **offline scripted mode**, not promises for live Gemini or every build:

| Input | Readiness reference | Offline audit reference |
|---|---|---|
| Good | 21 passed, 0 warnings, 0 blockers | 0 findings, 11 claims supported |
| Flawed custom upload | 19 passed, 2 warnings, 0 blockers | 17 findings: 8 critical, 6 high, 3 medium |

A different live Gemini result is not automatically a failure. Evaluate hard invariants, evidence support and false positives, and record the exact run/build/model.

## 5. Run edge-case tests

Use a **disposable synthetic project** for each edge case. Do not overwrite either primary dataset.

- `absolute_absence_compound.md`: must be classified as an absolute-absence claim even though the sentence also contains a non-detection phrase.
- `invalid_timestamp_observations.csv`: readiness should identify the invalid timestamp with file/row/field context.
- `invalid_boundary_unclosed.geojson`: GeoJSON should be rejected or clearly warned according to the technical validation contract; no silent geometry repair.
- `invalid_coordinates.geojson`: out-of-range coordinates should not be plotted as valid.
- `invalid_json.geojson`: malformed JSON should be rejected with a useful diagnostic.
- `empty_observations.csv`: should be distinguished from a valid but empty observation register; it must not create invented observations.

Record actual results in `EXCELLENCE_SCORECARD.csv` and `DEFECT_LOG.csv`.

## 6. Security tests

First apply the hardening patch and rebuild. Then run:

```bash
python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api
```

It prompts for each role's email/password without echoing passwords. It checks login identity, administrator-only user management, disabled self-registration, role approval restrictions, auditor export restrictions and read-only project creation denial.

Optional login-throttle test:

```bash
python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api --check-login-throttle --confirm-rate-limit
```

This makes 12 rapid attempts against a non-existent account and can rate-limit the caller IP for approximately 60 seconds. Run it last.

Additional manual security tests are in `SECURITY_ACCEPTANCE.md`. Use only disposable accounts and projects. Never use the script-injection string on a real account.

## 7. Privacy/coordinate tests

The `privacy/` fixtures are synthetic examples for the coordinate-scanner test functions and authorised privacy workflow:

- `coordinate_bearing_survey_excerpt.pdf`
- `coordinate_bearing_notes.docx`
- `synthetic_location.gpx`
- `synthetic_location.kml`
- `synthetic_location.kmz`
- `photo_with_gps_exif.jpg`
- `photo_without_gps.jpg`

Important: GPX/KML/KMZ are included to test the privacy scanner's format handling, not to imply that those extensions are accepted by the ordinary evidence-upload endpoint. The current upload allowlist is narrower.

Test default redaction, role-based exact-coordinate access, PDF redaction, source-view permissions and evidence-ZIP export permissions. Never use real bat roost coordinates in this pack.

## 8. Docker/Nginx acceptance

Run the Docker acceptance script. Also perform these manual persistence checks:

1. Upload a synthetic source file and record its hash.
2. Run an offline audit to the approval gate.
3. Restart the backend and verify that the run state, execution trace, review state and evidence snapshot remain coherent.
4. Open Evidence Files after refresh and confirm the file list repopulates.
5. Download the evidence appendix as an authorised role and verify each hash.
6. Back up to `./local-backups` and check SQLite integrity.
7. Restore into a scratch location, never over the live data volume.

If an awaiting-approval audit does not recover cleanly after restart, record a high-severity defect. Do not hide the issue by accepting a status label that conflicts with the persisted state.

## 9. Live Gemini validation

Live model calls transmit the selected evidence/context to Google's Gemini service. Use only the synthetic fixtures in this pack and check your provider terms/quota before proceeding.

Set `GOOGLE_API_KEY` in the local backend `.env`, then run the serial live test:

```bash
bash scripts/live_gemini_acceptance.sh
```

Equivalent command:

```bash
docker compose exec -T -e FIELDPROOF_AGENT_MIN_INTERVAL=12 backend \
  python evaluate.py --scenarios clean,flawed,absence,inject \
  --live --iterations 1 --output /data/runs/evaluations/excellence-live
```

Run the offline suite separately:

```bash
docker compose exec backend python evaluate.py --scenarios all --iterations 1
```

Do not mix offline and live results in one aggregate without retaining the `mode` field. Never describe offline scripted output as an AI-model judgement.

Investigate every clean-scenario false-positive. The previously recorded `CLEAN-001` is a known issue and must remain visible until reproduced, explained and fixed or explicitly accepted with a documented limitation.

## 10. Independent ecological sign-off

Complete `forms/ECOLOGIST_SIGNOFF_FORM.md` with a real, appropriately qualified independent ecologist. The reviewer must inspect the rulebook, sources, thresholds, scope, limitations, claim semantics, and false-positive/false-negative behaviour.

Do not invent membership numbers, credential verification or signatures. Until this form is genuinely completed, the ecological rulebook remains `pending_ecologist_review` and the professional-validation score remains `Not assessed`.

## 11. What “Excellent” means

The scorecard defines **Excellent as the target**. It does not pre-fill results. For each dimension, record:

- Actual outcome.
- Evidence file or test-run ID.
- Build/commit identifier.
- Reviewer.
- Outstanding defect IDs.

A dimension can be marked Excellent only after its defined acceptance evidence exists. If the application remains a single shared local workspace, rate it only against that declared local scope; do not claim tenant isolation or production multi-tenancy.

## 12. Suggested order

1. Apply hardening patch and verify clean inputs.
2. Run good control, then flawed control.
3. Run edge-case readiness/guardrail tests.
4. Run role/security probes.
5. Run coordinate privacy tests.
6. Run Docker/Nginx and restart/persistence tests.
7. Run offline 9-scenario evaluation.
8. Run selected live Gemini scenarios serially.
9. Obtain actual independent ecologist sign-off.
10. Close every critical/high defect or document an explicit release block.

The objective is not a perfect-looking report. It is a defensible record showing which areas achieved excellent test evidence and which still need work.
