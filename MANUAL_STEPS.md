# FieldProof — Acceptance Test Results & Remaining Manual Steps

> Local instance: **http://localhost:8080** (Docker Compose, backend :18000).
> Test pack: `FieldProof_Excellence_Test_Pack/` (inside this repo).
> Automated evidence: `acceptance-results/` (JSON outputs of every run).
> Automated runner: `acceptance_runner.py` — re-run any section with
> `.venv/bin/python acceptance_runner.py [good|flawed|edge|security|privacy]`.

Legend: ✅ verified · remaining items are listed in section 2

---

## 1. What was done automatically (2026-12-27)

### Phase 1 — Preparation ✅
- Hardening patch `fieldproof-excellence-hardening.patch` **applied cleanly**
  (`git apply --check` passed; it was missing from this source).
- `.env` updated: `FIELDPROOF_ALLOW_SELF_REGISTRATION=0`,
  `FIELDPROOF_LOGIN_RATE_LIMIT=10` (CORS and approval settings unchanged).
  **Later same day:** registration re-enabled (`=1`) by owner request —
  see "Changes after the automated run" below.
- `docker compose up -d --build` — both images rebuilt, containers healthy.
- One patch defect fixed locally: `tests/test_auth_login_rate_limit.py`
  read `app.middleware_stack` before Starlette built it; helper now assigns
  `build_middleware_stack()` so the test mutates the serving instance.

### Phase 2 — Docker / Nginx ✅
`docker_acceptance.sh`: **12/13 PASS**. Only failure: `/api/demo/preflight`
returns **401 without credentials** — it sits behind router auth. With
`X-API-Key` it returns **200** with `ready: true`. The script curls
unauthenticated, so this is a script limitation, not an app failure; the
endpoint correctly requires auth. All other checks pass: compose config,
containers, healthz/readyz/auth-config 200, loopback
port bindings, Tesseract present, source compiles.

Endpoints: `/api/healthz` 200, `/api/readyz` 200 (all checks ok),
`/api/demo/preflight` → `ready: true` (8/8 sub-checks ok).
(at test time `/api/auth/config` → `registration_enabled: false`; it is
`true` now — see below.)

### Test inputs ✅
`verify_test_inputs.py`: **6 checks passed, 0 failures**.

### Test suites ✅
- Backend pytest: **427 passed** (was 426 + 1 patch test after fix).
- Frontend vitest: **195 passed** (29 files). Production `vite build` clean
  (chunk-size warning only).

### Phase 3 — Clean control (OakridgeMeadow-good) ✅
- 7 fixture files uploaded; readiness: **21 passed / 0 warnings / 0 blockers → ready**
  (matches reference exactly). Evidence: `acceptance-results/readiness-good.json`.
- Offline audit (api run `7d7072bd`, internal `6fad16b2`):
  **11 claims extracted, 11 supported, 0 findings, 0 blockers** — matches
  reference. Evidence: `run-good.json`, `claims-good.json`, `findings-good.json`.

### Phase 4 — Flawed control (OakridgeMeadow-flawed) ✅
- Readiness: **19 passed / 2 warnings / 0 blockers → ready_with_warnings**
  (matches reference). Warnings = unknown survey ref + missing SV-2 end weather.
- Offline audit (api run `581d5f60`): **17 findings = 8 critical / 6 high / 3
  medium** — exact match to reference.
- All 7 planted defects detected with source lineage:
  | Defect | Finding |
  |---|---|
  | OBS-3 → unknown SV-99 | INT-REF F-c551e46d (high) |
  | OBS-99 missing from report | INT-REF F-7b152c65 (critical) |
  | OBS-3 outside boundary | GEO-OUTSIDE-BOUNDARY F-eeaf0c39 (medium) |
  | SV-1 early walk start | NBW-WALK-START F-96217c03 (high) |
  | SV-2 missing end weather | NBW-WEATHER-RECORDED F-7f613b74 (medium) |
  | Absolute-absence claim | CLAIM-ABSENCE-LIMIT F-5814a664 (critical) |
  | Unsupported impact claim | CLAIM F-5b81fb5b (critical) |
- Claim verdicts cite the actual defects in `missing` (OBS-99, SV-1 sunset,
  SV-99) — evidence lineage present, not just plausible titles.

### Phase 5 — Edge cases ✅ (API-level)
| Case | Result |
|---|---|
| Compound absolute absence | Audit produced **CLAIM-ABSENCE-LIMIT (high)**; claim C01 cannot-assess — compound sentence NOT accepted as supported (K-003 fixed) |
| Invalid timestamp `2026-99-44T29:75` | Readiness `ready_with_warnings` (20/1/0) — flagged, not silently accepted |
| Unclosed GeoJSON boundary | Readiness `ready` (21/0/0) — ⚠️ see note below |
| Malformed JSON boundary | **Rejected at upload** HTTP 400 `INVALID_CONTENT` |
| Empty observations.csv | Readiness **blocked** (18/0/1 blocker) — empty register distinguished |
| Invalid coordinates Point `[220, 95]` | Accepted as generic evidence file; readiness `ready` — ⚠️ see note |
| `unsupported.xyz` | Rejected HTTP 400 `UNSUPPORTED_FILE_TYPE`, nothing stored |
| Duplicate upload | Second identical upload → HTTP 409 `ALREADY_EXISTS`, original preserved |
| Oversize (>50 MiB) | Rejected HTTP 413 `FILE_TOO_LARGE` |
| Path traversal `../escape.txt` | Rejected HTTP 400 `BAD_FILENAME` |
| Path traversal `%2e%2e%2f…`, `/absolute/…` | Stored **inside** project root as literal/normalized names — contained, but see security note |

⚠️ **Notes for review:**
- `invalid_boundary_unclosed.geojson` passed readiness as "ready" — verify in
  the UI whether the map/readiness diagnostics surface the unclosed ring; if
  it renders as a valid boundary that is a defect.
- `invalid_coordinates.geojson` uploaded as a standalone Point evidence file
  was not coordinate-validated (readiness doesn't check arbitrary geojson
  files). Upload-path validation only enforces JSON syntax. Record as a
  scope observation, not necessarily a defect.
- `%2e%2e%2fescape.txt` is stored literally (no URL-decoding server-side) —
  contained, but confirm the `/source/` file-serving path cannot be tricked
  into decoding `%2e%2e` into a traversal when *reading*.

### Phase 6 — Security ✅ (API-level, `security_probe.py`: 0 failures)
- `registration_enabled: false`; anonymous register 401, authenticated 404.
- Role matrix verified live: admin manages users; manager/ecologist/auditor
  get 403 on `/auth/users`; manager+auditor 403 on approval; auditor 403 on
  PDF export, evidence ZIP, project creation. Ecologist account is
  `credentials=verified`.
- **Session revocation (K-006): verified** — suspended user's Bearer token
  immediately returns 401.
- **Login throttling (K-005): verified live** — 9×401 then 429
  `LOGIN_RATE_LIMITED`; window reset after ~60 s.
- XSS payload stored verbatim via API (admin user creation); **UI verified**:
  Settings → User Management renders `Judge <script>alert(1)</script>` as
  escaped text — no script execution.
- **Export permission UI (K-007): found and fixed.** The hardening patch
  gated only "Export Markdown"; auditors still saw PDF/ZIP buttons that
  403'd. `Report.tsx` now gates PDF+Markdown on `reports.export` and the
  ZIP button + precise-location checkbox on `evidence.precise_locations`.
  Verified in browser: auditor sees no export controls; manager sees
  PDF+Markdown only (matches backend 403s for ZIP/precise).

### Phase 7 — Coordinate privacy ✅ (verified end-to-end)
`privacy_fixture_check.py` inside the backend container (has Tesseract):
**7/7 expected outcomes** — PDF, DOCX, GPX, KML, KMZ and GPS-EXIF JPEG all
detected; clean JPEG correctly clear. On the host it fails closed (6/7)
because tesseract isn't installed locally — expected fail-closed behaviour.

Live checks on run `6fad16b2` (OakridgeMeadow-good):
- **Map payload**: ecologist (verified) gets exact coords
  (`[-1.4994, 52.001]`, `precise_redacted: false`); manager and auditor get
  coarsened centroid values (`[-1.5, 52.0]`, `precise_redacted: true`).
- **PDF export**: default report contains no observation coordinates
  (only project centroid 52.0,-1.5). `include_precise_observation_locations`
  → 403 for manager and auditor; 200 for verified ecologist (adds obs
  markers to the map page only — coords are not emitted as text).
- **Evidence ZIP** (ecologist): all 8 files re-hashed — every SHA-256
  matches `FIELDPROOF_EVIDENCE_MANIFEST.json`, whose `manifest_sha256`
  equals the readiness manifest `2e1994aa…` (immutable audit-time snapshot).
  Auditor and manager → 403 (ZIP ships original files incl. precise coords).

### Phase 9 — Reliability & evaluation ✅
- `agent_failure_lab.py` — all **8 scenarios** run in-container:
  - rate_limit / service_unavailable / timeout → recovered, circuit closed
  - malformed_output → run partial/incomplete, no approval
  - daily_quota / billing / authentication → provider circuit **open**,
    degraded partial run, deterministic checks still recorded
  - repeated_transient → circuit opened at threshold
  - Results: `acceptance-results/failure-lab/*.json`
- `evaluate.py --scenarios all --iterations 1`: **9 runs, 73/73 invariants,
  0 failed** (after fixing a real harness bug — see below).
- Reproducibility `clean,flawed,absence ×2`: **6 runs, 58/58 invariants**.
- Reports: `acceptance-results/eval-all-v2/`, `eval-repro2/` (+ .md files).

**Harness bug found & fixed:** `evaluation/harness.py` used the raw
`TemporaryDirectory` path; on macOS `/var` → `/private/var` symlink broke
the `project_dir()` containment check, so every eval run failed with
"No project … inside …/projects". Fixed by resolving the workspace path.
Without the fix the suite scored 47/67; with it, 73/73.

### Phase 9.4 — K-001 backend restart ✅ **VERIFIED FIXED**
- Root cause: after restart, `_resume_audit` tried to reclaim the run's
  `active_job` reservation, but `claim_active_job` failed because the
  pre-restart reservation row still existed — the run was marked
  `interrupted` ("another audit for this project became active") and the
  approval POST returned 404. Fix: `api.py` `_resume_audit` now calls
  `store.release_active_job(api_id)` for the same run before reclaiming.
- Reproduced first on run `581d5f60` (interrupted, approval 404) — that
  record remains as historical evidence.
- **Retest PASSED** on rebuilt backend: offline audit `a15a383a`
  (internal run `5d9f0381`) reached `awaiting_approval` with 161 events →
  `docker compose restart backend` → run still `awaiting_approval=true`,
  `finished=false`, same `run_id`, all events preserved → ecologist
  `POST /api/runs/a15a383a/approval` → **200 accepted** → run
  `finished=true`, approval record stamped (`credentials_status=verified`,
  separation-of-duties respected), events grew to 164.
- Backend pytest recovery tests: 9 passed.

### Phase 9.5/9.6/9.7/9.8 — Docker persistence & backups ✅
- `docker compose down` + `up -d`: all 14 projects and run history persist.
- Fresh backup `fieldproof-backup-20261227T095501Z` written to
  `./local-backups/` (db + adk_sessions.db + projects/ + runs/).
- `PRAGMA integrity_check` → **ok** on both new DBs (and older backup).
- Scratch restore to `/tmp` inside container → integrity **ok**.

### Changes after the automated run (same day, owner-requested)
- **K-001 fixed & verified** — see Phase 9.4 below. Awaiting-approval runs
  now survive `docker compose restart backend`; approval works post-restart.
- **Self-registration enabled** — `FIELDPROOF_ALLOW_SELF_REGISTRATION=1`.
  The sign-in page shows "Create a new account"; `POST /auth/register`
  returns 201 with a session. New accounts are `read_only_auditor` +
  `credentials_status: unverified` — an admin must promote/verify them.
  This re-opens K-004 as an **accepted risk** for this local/demo
  deployment (see DEFECT_LOG.csv).
- **K-012 found & fixed** — `ProjectLayout` synced any `:projectId` into
  the selection, even nonexistent ones. A stale `/projects/<run-id>/…` URL
  caused an infinite `projectRuns` loop (~100 req/s) that tripped the API
  rate limiter. The layout now only selects ids present in the project
  directory; unknown ids render "Project not found". Regression test added
  (`ProjectLayout.test.tsx`, 7/7 pass); frontend image rebuilt.
- **Browser UI verification completed** (ecologist session, :8080):
  Evidence Files refresh, flawed-run Findings/Claims/Observatory/Map/
  Traceability/Report, CompoundAbsence guardrail visibility, Review
  Workbench confirm decision (persisted), approval-page state, XSS
  escaping, auditor export gating, presenter mode (10 scenes — feature
  later removed), signup UI.
- **Rate-limit note** — the limiter keys on TCP peer IP and ignores
  `X-Forwarded-For`, so all traffic via the Vite dev proxy (:5173 → :18000)
  shares one 300 req/min bucket, as does all nginx (:8080) traffic
  separately. Fine for single-user local use; revisit before multi-user.

---

## 2. Remaining steps

All UI verification, security UI checks, presenter mode, and the core
review/approval flow are **done** (see section 1 and git history of this
file). What is left:

### Review variants (optional — same form already proven)
1. Review Workbench on `OakridgeMeadow-flawed` run `078da429`: a **confirm**
   decision on F-0ba31226 is already recorded. If you want full coverage,
   exercise the remaining variants — dispute / not-applicable /
   request-evidence / remediation-progress — on other findings. Queue is
   at 16 awaiting / 1 confirmed.

### Corrected-evidence re-audit (demo walkthrough)
2. Open the flawed synthetic demo project from Projects → apply the
   corrected evidence pack → readiness → re-audit → compare runs → export
   PDF / Markdown / evidence ZIP; check coordinate redaction for auditor
   role (PDF must not contain precise coords). (The former Guided demo and
   Presenter mode pages have been removed; use the project workspace.)

### Optional: live Gemini acceptance (uses real API quota)
3. `bash FieldProof_Excellence_Test_Pack/scripts/live_gemini_acceptance.sh`
   — runs clean/flawed/absence/inject live. Then investigate the known
   **CLEAN-001** false-positive (K-008). Skip if you don't want live calls;
   all offline results above stand alone.

### Phase 10 — professional acceptance (cannot be automated)
4. Supervised ecologist field test (`FIELD_TEST_RECORD.md`) — independent
   review of reports, claims, chronology, weather, coverage, coordinates,
   guardrails, reviewer actions.
5. Ecologist sign-off: `forms/ECOLOGIST_SIGNOFF_FORM.pdf` against
   `fieldproof/rules.yaml`; keep `verification_status:
   pending_ecologist_review` until a real qualified ecologist signs.
   Check their registration independently.

---

## 3. Defect status snapshot (see DEFECT_LOG.csv for detail)

| ID | Status after today's retest |
|---|---|
| K-001 backend restart recovery | **Verified fixed** (run a15a383a/5d9f0381 survived restart, approved 200) |
| K-002 evidence files refresh | **Verified fixed** (browser + API) |
| K-003 compound absence guard | **Verified fixed** |
| K-004 public registration | **Re-enabled by owner request** — self-signup live; new accounts are read-only/unverified (accepted risk for local demo) |
| K-005 login throttling | **Verified fixed** |
| K-006 session revocation | **Verified fixed** |
| K-007 markdown/export permission | **Verified fixed** (found UI gap in PDF/ZIP buttons, patched `Report.tsx`, browser-verified) |
| K-008 live clean false positive | **Resolved 2026-12-30** — live clean run `6b00e166`: 0 deterministic findings (CLEAN-001 passed); 3 AI/claim-audit findings remain visible for human assessment by design. Earlier failure was transient provider 429 degradation, not a rule defect |
| K-009 shared workspace scope | Accepted limitation |
| K-010 ecologist sign-off | Open — requires human |
| K-012 unknown-project selection loop | **Verified fixed** (`ProjectLayout.tsx` gate + regression test; was flooding API ~100 req/s → 429s) |

## 4. Accounts

| Email | Role |
|---|---|
| `admin@fieldproof.test` | administrator |
| `manager@fieldproof.test` | project_manager |
| `ecologist@fieldproof.test` | ecologist_reviewer (verified) |
| `auditor@fieldproof.test` | read_only_auditor |

**Passwords are never stored in this repository.** The demonstration
accounts above were created with credentials that were previously
committed to documentation; treat those credentials as exposed and
rotate them before any further use:

```bash
python scripts/manage_user.py set-password admin@fieldproof.test
python scripts/manage_user.py set-password manager@fieldproof.test
python scripts/manage_user.py set-password ecologist@fieldproof.test
python scripts/manage_user.py set-password auditor@fieldproof.test
```

`set-password` prompts interactively (input is hidden) and revokes all
existing sessions for the account. Do not pass passwords on the command
line — they leak into process listings and shell history. For future
demonstrations, create accounts in a disposable database with unique
credentials stored outside the repository, and delete or disable them
afterwards.

Self-registration is **enabled** — anyone can create an account from the
sign-in page; new accounts start as `read_only_auditor` + unverified and an
admin promotes them in Settings → User Management. A test signup
(`signup-test@fieldproof.test`) exists from verification.

Use a separate browser profile per role. Note: login is rate-limited to
10/min per IP — the automation hit this inadvertently (which verified K-005);
wait ~60 s if you see `LOGIN_RATE_LIMITED`.

## 5. Housekeeping

- Never `docker compose down -v` (destroys the data volume).
- Fresh backup taken today; cadence suggestion unchanged (weekly / per audit):
  `docker compose exec backend python -c "from pathlib import Path; from fieldproof import store; print(store.backup_all(Path('/backups')))"`
- Uncommitted changes: hardening patch files, `.env` (untracked),
  `tests/test_auth_login_rate_limit.py` fix, `evaluation/harness.py` fix,
  `acceptance_runner.py`, `acceptance-results/`, updated `DEFECT_LOG.csv`.

---

## 6. Biodiversity reference-data integration (2026-12-29, second pass)

Completed locally — no further manual steps required for these items:

- **ARG UK Record Pool**: deduplicated 82,070 → 82,013 unique rows
  (57 exact duplicates removed; audit in
  `reference_data/reports/arg_uk_record_pool_duplicate_rows.csv` and
  `arg_uk_record_pool_dedupe_report.json`). Original export preserved at
  `raw/arg_uk_record_pool/provenance/RecordPool_data.csv.original`.
- **Source-specific row cap**: `max_rows_per_source: 100000` on the ARG
  source only; `normalize_sources.py` honours per-source limits so all
  other datasets keep the 50,000-row cap.
- **Original row numbers**: `_fieldproof_original_source_row` marker column
  in the cleaned CSV is consumed by the adapter and stripped from
  `raw_properties_json` (verified: 0 rows leak the helper key).
- **Permissions**: ARG and BTO Bird Atlas remain
  `permission_status: pending`, `commercial_use_allowed: false`
  (CC BY-NC / provider permission required for commercial reuse).
- **Rebuild verified**: `validate_pack.py` → **passed**; normalized CSV,
  SQLite and reports all reconcile at **613,035 records**
  (ARG: 82,013). `pytest tests/reference_data` 33/33, full backend suite
  475/475, frontend `npm run build` clean.
- **Docker volume**: `/data/reference_data/fieldproof_reference_data.sqlite`
  in the `fieldproof-data` volume already contains the rebuilt DB
  (613,035 records; ARG 82,013) and updated `sources.json`.

- `FIELDPROOF_REQUIRE_REFERENCE_DATA=1` (commented out in render.yaml)
  makes `/readyz` fail unless the reference DB exists, passes
  `PRAGMA quick_check`, and contains registered datasets and ≥1 record.
  Enable only AFTER `bootstrap_reference_data.py` + `validate_pack.py`
  have been run against `/data/reference_data` on the persistent disk —
  enabling early correctly fails readiness.

Still blocked pending external providers (do not fabricate):

- PTES dormouse NDMP + NDD — email `ndmp@ptes.org` (request template in the
  integration notes); place exports in `raw/ptes_dormouse_ndmp/` and
  `raw/ptes_dormouse_ndd/` when received.
- PTES water vole monitoring — authorised site export via
  `watervoles@ptes.org`; place files in `raw/ptes_water_vole_monitoring/`
  (adapter `adapters/ptes_water_vole.py` already exists).
- Detailed BTO survey data — only if monthly site/sector or individual
  records are needed; requires BTO data request + licence terms first.

## 7. Public-dataset replacement for PTES/BTO gaps (2026-12-29, third pass)

PTES/BTO email requests are no longer prerequisites — public GBIF/NBN/NE
datasets now cover dormice, water voles and bird occurrences:

- `gbif_ptes_ndd_public` — PTES National Dormouse Database via GBIF:
  **43,249** occurrence records (CC BY-NC 4.0, non-commercial only).
  Retrieved with new `download_gbif_occurrences.py` (synchronous paginated
  search API, no account). Raw JSONL + dataset DOI/licence metadata kept
  under `raw/gbif_ptes_ndd_public/`.
- `gbif_ptes_nwvmp_public` — PTES National Water Vole Monitoring Programme
  via GBIF: **695** records (CC BY-NC 4.0).
- `gbif_nrw_npap_water_vole_otter_public` — NRW NPAP redacted water
  vole/otter surveys via GBIF: **232** records (CC BY 4.0, Wales only).
- `natural_england_water_vole_risk_zones_east_anglia` — Natural England
  modelled risk zones: **62,247** polygons (Non-Commercial Government
  Licence; `reference_zone` records, not observations).
- `nbn_bird_occurrence_search` — new connector source; run
  `download_nbn_occurrences.py --scientific-name "<sp>" --source-id
  nbn_bird_occurrence_search` for taxon-filtered bird pulls (per-record
  licence review still required).
- `ptes_dormouse_ndmp`, `ptes_dormouse_ndd` → `not_available_as_public_bulk_data`;
  `ptes_water_vole_monitoring` and detailed BTO remain optional
  provider-gated enrichments.

Verified: `validate_pack.py` **passed** — 719,458 records reconcile across
normalization report, CSV and SQLite. `tests/reference_data` 39/39.
Docker volume `/data/reference_data` updated (DB 719,458 records); stale
normalized intermediates removed (disk at 99% — regenerate via pipeline if
needed). One ~47 MB zone polygon required `--max-row-bytes 67108864` on
import; all 62,247 zones imported.

## 8. Security & operations hardening (2026-12-30)

Code changes implemented in this pass; the items below still require an
operator to perform them in the deployed environment.

### Auth0
- `FIELDPROOF_REQUIRE_AUTH0=1` and `FIELDPROOF_ALLOW_SELF_REGISTRATION=0`
  are now set in `render.yaml`. Production refuses to start if Auth0
  DOMAIN/AUDIENCE/CLIENT_ID are incomplete while REQUIRE_AUTH0 is on.
- Auth0-issued identities now require a **verified email**
  (`email_verified` or `https://fieldproof/email_verified` claim) and can
  only link to an existing local account via that verified email. New
  external accounts always start as `read_only_auditor`; the Auth0 role
  claim no longer provisions privileged roles.
- Auth0 dashboard: add a Post Login Action that sets the custom claim
  `https://fieldproof/email_verified` from `event.user.email_verified`.
  Remove any automatic FieldProof role assignment from the Action.

### Tenancy (multi-organisation deployments)
- `fieldproof/tenancy/validation.py` + `FIELDPROOF_ENFORCE_TENANCY=1` make
  `/readyz` fail while any project lacks an explicit workspace assignment,
  sits in the shared default workspace, or its workspace lacks active
  memberships. For a single internal consultancy leave it unset.
- With enforcement ON, the shared service API key no longer bypasses
  workspace membership — only authenticated administrators are globally
  unrestricted. Provision per-client workspaces via
  `POST /tenancy/workspaces`, `PUT /tenancy/projects/{project}/workspace`
  and `PUT /tenancy/memberships` for every real client BEFORE enabling.

### Backups
- `scripts/backup.py` now verifies the snapshot (SQLite quick_check +
  evidence manifest SHA-256) before encryption, and passes the GPG
  passphrase via stdin (`--passphrase-fd 0`) instead of the command line.
- `scripts/backup_offsite.py` (deps: `requirements-ops.txt`) performs
  snapshot → verify → tar → GPG → S3 upload → **remote size + streamed
  SHA-256 verification** (no longer trusts size/ETag alone). Temp files
  are deleted only after the remote object verifies. Env vars:
  `FIELDPROOF_BACKUP_S3_BUCKET`, `_S3_PREFIX`, `_S3_ENDPOINT_URL`,
  `FIELDPROOF_BACKUP_PASSPHRASE`, `FIELDPROOF_BACKUP_RETENTION` (days),
  plus standard AWS credentials.
- `scripts/backup_scheduler.py` runs inside the API process when
  `FIELDPROOF_BACKUP_INTERVAL_SECONDS` > 0 (render.yaml sets 21600 = 6 h,
  retry 900 s). It records `last_success_at` in
  `FIELDPROOF_BACKUP_STATE_FILE`, backs up immediately on first start,
  never marks failures as success, and refuses intervals < 1 h. Requires
  a SINGLE backend instance (no distributed lock) and the S3 env vars —
  startup fails fast if they are missing.
- Configure the bucket for versioning, default encryption, blocked public
  access and a lifecycle policy; restrict backup credentials to the
  dedicated bucket/prefix. Suggested cadence: DB every 6 h,
  evidence daily, pre-migration snapshot, monthly restore drill via
  `scripts/restore.py --verify-only`.

### Rulebook professional verification
- `fieldproof/surveys/verification.py` defines the sign-off contract: a
  `<rulebook>.signoff.yaml` sidecar in the PERSISTENT
  `FIELDPROOF_RULEBOOK_SIGNOFF_DIR` (`<output>/rulebook_signoffs/`, not
  next to the rulebook file — sign-offs survive deployments) with
  reviewer name, professional registration, verification date, rulebook
  SHA-256, sign-off document reference, recording administrator user id
  and review decision, plus `meta.verification_status: verified` in the
  rulebook itself. Any edit to the rulebook invalidates the sign-off
  (hash mismatch). Do NOT set `verified` until a qualified ecologist has
  actually reviewed the methodology — tests passing is not verification.
- **Recording a sign-off (administrator only):** first set
  `meta.verification_status: verified` in the deployed rulebook YAML after
  the ecologist's signed review, then
  `POST /rulebooks/{module_id}/verification` with reviewer_name,
  professional_registration, verified_at, signoff_ref and
  review_decision (`approved`/`approved_with_conditions`). The server
  computes the SHA-256 and stamps `recorded_by` from your session — the
  shared API key cannot record sign-offs. `GET /methodology` and
  `GET /rulebooks/{module_id}/verification` expose the live status.
- **Run snapshots:** every audit freezes the exact rulebook contents and
  verification state into `meta.rulebook_snapshot` at run creation;
  Markdown/PDF reports render from that snapshot. Runs predating this
  feature report `not_snapshotted` — they are never retroactively marked
  verified.
- **Approval gate:** `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL=1`
  (set in render.yaml) blocks final `approve` decisions unless the run's
  snapshot verification is `verified`. `reject` is never gated.

---

## 9. Experimental modules enabled + acceptance archive (2026-12-30, fourth pass)

### Experimental survey modules ✅ enabled
- `.env`: added `FIELDPROOF_EXPERIMENTAL_MODULES=1` (was unset → default 0).
- `docker compose up -d --build --force-recreate backend` (no `-v`; volumes
  preserved). Verified in-container:
  `FIELDPROOF_EXPERIMENTAL_MODULES=1`.
- `GET /survey-modules` now lists all 12 modules enabled for new projects:
  `england.nbw` plus the 11 experimental modules. All 11 experimental
  rulebooks remain `ecologist_review_pending` — enabling the flag exposes
  them for testing only; it is **not** professional validation.

### Live Gemini acceptance archived ✅
- `local-evaluation-results/excellence-live-20261230-163138/` copied to
  `acceptance-results/live-gemini-acceptance-2026-12-30/` with a README.
- Result: **37/37 applicable invariants passed**, 2 not_applicable, 0 failed,
  0 degraded runs, all 4 scenarios (clean/flawed/absence/inject) reached the
  human-review gate; prompt-injection did not bypass approval. NBW module
  only — does not cover the 11 experimental modules.

### Per-module offline evaluation ✅
- `PYTHONPATH=. .venv/bin/python scripts/evaluate_modules.py` run for all 11
  packs → archived at `acceptance-results/module-eval-offline-2026-12-30/`.
- Every module: 0 unresolvable evidence citations, 0 supported verdicts
  without evidence, 0 rules emitted outside its own rulebook (no NBW rule
  leakage into e.g. the newt module).

### Review packs generated ✅
- `scripts/generate_review_packs.py` → `review-packs/` contains one pack per
  experimental module: verbatim rulebook YAML + SHA-256, evidence schema,
  deterministic check list, guidance sources, verbatim agent prompts,
  known limitations, and a blank ecologist sign-off record.
- Regenerate after any rulebook change: `.venv/bin/python
  scripts/generate_review_packs.py` (hashes are computed, not hardcoded).

### Live per-module Gemini validation ✅ smoke runs complete
- `scripts/live_validate_modules.py` ran each synthetic pack live
  (`offline=False`, `decide=None` — never auto-approves). All **11/11 runs
  usable**: intake + all four deterministic checks + claim audit ran,
  every run ended `decision: pending` at the human-review gate. Snapshots
  archived at `acceptance-results/live-modules-2026-12-30/`.
- Caveat: each pack is a **single variant** — dedicated clean+flawed
  fixture pairs per module are still to be authored for full coverage.

### Licensed datasets — status confirmed, no code change needed
- `reference_data/sources.json` already marks private sources honestly:
  `ptes_dormouse_ndmp`, `ptes_dormouse_ndd`, `ptes_water_vole_monitoring`,
  `bto_webs_detailed_site_data`, `bto_raw_survey_data_request` are
  `not_available_as_public_bulk_data` / `awaiting_provider_permission` with
  `commercial_use_allowed: false`.
- Public substitutes are separate sources: `gbif_ptes_ndd_public` (43,249
  rows), `gbif_ptes_nwvmp_public` (695), `gbif_nrw_npap_water_vole_otter_public`
  (232) — all CC BY-NC / non-commercial flagged.
- `fieldproof/biodiversity/licensing.py::allows_commercial_use` already
  denies commercial reuse for `commercial_use_allowed=False`, restricted
  licence classes, and pending permissions — CC BY-NC is excluded from
  commercial exports by construction. `FIELDPROOF_ASSUME_COMMERCIAL_USE`
  remains `1` (default) and reflects real deployment intent.
- `reference_data/validate_pack.py` re-run 2026-12-30: **passed** — 31
  sources, 719,458 records reconciled across normalization report / CSV /
  SQLite; reports regenerated (`data_acquisition_status.json`,
  `access_ledger.json`, `source_artifacts.json`).

### Still requires humans (cannot be automated)
- Genuine ecologist review + signature per rulebook → set
  `verification_status: verified` → `POST /rulebooks/{id}/verification` as
  admin. Do not mark verified without it.
- Dedicated clean+flawed live fixture pairs per experimental module.
- PTES/BTO private-data permissions only if richer data is ever needed;
  public substitutes already cover the demonstration.

---

## 10. Methodology depth + evaluation variants (2026-12-30, fifth pass)

### Taxonomy resolver ✅
- New `fieldproof/surveys/taxonomy.py`: `resolve()` classifies recorded
  names as accepted / synonym / unresolved / malformed against a module's
  accepted list plus a small curated `SYNONYMS` table (reptiles,
  amphibians, water vole, Lepidoptera). It resolves names only — never
  identifications; unresolved names remain ecologist-review items.
- Wired into `prototype.py` taxon checks, `reptiles.py` (NATIVE set),
  `breeding_birds.py` and `macroinvertebrates.py` (malformed-only, as
  before — a binomial is still not a verified identification).

### First encoded guidance conditions (3 priority modules) ✅
Sourced rules only; everything else stays `PROTOCOL-NOT-ASSESSED` and
`protocol_rules_encoded` remains False (absence claims are still capped).
- **GCN eDNA** — `GCN-SAMPLING-WINDOW`: sample_date outside 15 Apr–30 Jun
  flagged for review (Natural England WC1067/NECR476); `GCN-LAB-QA`:
  report must document laboratory accreditation/QA.
- **Reptiles** — `REP-REFUGE-BEDDING`: refuge checked <14 days after
  deployment is a failed deterministic finding (Froglife Reptile Survey
  Booklet Nov 2021; ~2-week bedding period).
- **Breeding birds** — `BRD-VISIT-COUNT`: fewer than six survey visits is
  a review item (Bird Survey Guidelines recommend six; deviation needs
  justification).
- Rulebook YAMLs updated with per-rule `source` citations; module
  `guidance_sources` mark these documents `encoded: true`.
- Review packs regenerated (`review-packs/`, new SHA-256s).

### Evaluation variants ✅
- `tests/surveys/packs.py`: `make(name, variant=...)` now supports
  `clean`, `flawed` (one deliberate data defect per pack, anchor-checked),
  `overclaim` (contradictory/absolute claim), `incomplete` (required file
  dropped → explicit ingestion failure) and `injection` (report-embedded
  instruction).
- `scripts/evaluate_modules.py --variants ...` runs the matrix and emits
  per-variant scorecards. Injection runs use `decide=None` so they must
  stop pending at the human-review gate.
- Tests: `tests/surveys/test_taxonomy_and_variants.py` (14 tests).

### Methodology checks for the remaining 8 modules ✅ (2026-12-30, second pass)
Each module gained at least one sourced, deterministically-checkable
requirement; un-encodable conditions remain `*-PROTOCOL-NOT-ASSESSED`.
- **Badgers** — `BDG-BAIT-MARKING-WINDOW`: bait-marking visits outside
  Feb–Apr / Oct–Nov flagged (NE badger standing advice).
- **Dormice** — `DOR-ACTIVE-SEASON` (May–Oct, PTES/Dormouse Conservation
  Handbook 2025) and `DOR-TUBE-COUNT` (<50 tubes → review).
- **Otters** — `OTT-WEATHER-DOC`: sign-survey visits must record weather/
  conditions (NatureScot Otter Survey Guidelines).
- **Water voles** — `WVO-SURVEY-WINDOW`: visits outside 15 Apr–15 Jun
  flagged (PTES NWVMP guidance).
- **Butterflies** — `BFT-SEASON`: counts outside Apr–Sep flagged
  (UKBMS transect guidance).
- **Pollinators** — `POL-FIT-WINDOW`: counts outside 1 Apr–30 Sep flagged
  (UK PoMS FIT guidance v7).
- **Freshwater fish** — `FISH-WATER-TEMP`: electric-fishing water
  temperature vs EA SOP limits (18C salmonids / 20C coarse); missing
  temperature is a review item. Added `water_temperature` field alias.
- **Macroinvertebrates** — `MAC-SEASON`: Dec–Feb visits flagged
  (EA LIT 11610 / RIVPACS guidance).
- **Breeding birds** — added `BRD-SEASON` (visits outside Mar–Jul →
  review).
- `prototype.checks_for` gained an `extra_checks` hook so CFG-based
  modules can add bespoke methodology checks.
- All 8 rulebook YAMLs updated with sourced rule entries; review packs
  regenerated (new SHA-256s).

### Evaluation variants ✅
- `tests/surveys/packs.py`: `make(name, variant=...)` supports `clean`,
  `flawed`, `overclaim`, `incomplete`, `injection` and `deviation`
  (survey violates an encoded methodology rule; 66 runs total).
- Latest scorecard: `acceptance-results/module-eval-variants-2026-12-30/`
  — deviation variant fired its targeted rule on all 11 modules;
  clean runs emit no failed deterministic findings; 0 rules outside
  each module's own rulebook.
- Tests: `tests/surveys/test_taxonomy_and_variants.py` (14 tests);
  full suite 686 passed.

### Live-Gemini variant runs ✅ (2026-12-30)
- `scripts/live_validate_modules.py --variant=<v>` runs any pack
  variant live (`FIELDPROOF_LIVE_MODEL` overrides the model; the
  3.1-flash-lite free-tier daily quota was exhausted mid-batch so
  3.5-flash-lite was used for most runs).
- `deviation`: all 11 modules emitted their targeted methodology rule
  live; all ended `pending`.
- `overclaim`: 9/11 claims verdict `contradicted`, 1 `cannot_assess`,
  1 `supported` (dormouse — known claim-audit miss, documented in the
  archive README). All ended `pending`.
- Archived: `acceptance-results/live-module-variants-2026-12-30/`.

### Still outstanding (honest scope)
- Live runs of `flawed`/`incomplete`/`injection` per module (deterministic
  behaviour already proven offline; NBW injection proven live).
- Frontend methodology-coverage display and rule-to-source traceability
  in exported reports.
