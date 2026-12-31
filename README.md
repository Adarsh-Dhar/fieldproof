# FieldProof

Evidence-audit pipeline for **night-time bat walkover (NBW) surveys in England**,
built on Google ADK. Eight specialist agents extract claims from survey reports,
deterministic checks verify the underlying records, an auditor weighs each claim
against the evidence, an adversarial reviewer challenges verdicts, a remediation
planner assigns closing actions, and a human reviewer approves or rejects.

This is an **evidence audit, not a regulatory certification**. It checks whether
the submitted documents are complete, internally consistent and consistent with
the Bat Conservation Trust *Bat Surveys for Professional Ecologists* (4th ed.,
amended 25 March 2024) — see `fieldproof/rules.yaml`.

## Quick start (recommended — Docker)

```bash
cp .env.example .env        # live audits use a Gemini key added in Settings (BYOK)
docker compose up -d --build
```

Then open **http://localhost:8080** — the Overview page starts with a guided
demonstration button. Provision the golden-path synthetic demo with
`./scripts/prepare_demo.sh` (idempotent; safe to re-run).

Operator scripts: `./scripts/start_local.sh`, `./scripts/stop_local.sh`
(keeps data), `./scripts/prepare_demo.sh`, `./scripts/reset_demo.sh`
(removes only synthetic `demo_*` projects).

## Quick start (development — no Docker)

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m demo.make_demo                        # creates demo/projects/{flawed,clean}
python -m fieldproof.cli flawed --offline       # no credentials needed
python -m pytest -q
```

With Gemini: add a key in the app's Settings → AI provider key (BYOK), set `GOOGLE_API_KEY` as a fallback (see `.env.example`), drop `--offline`, or run
`adk web .`, pick `fieldproof` and send the message `flawed`. Score repeated runs
with `python evaluate.py 5` (`--live` for real model runs).

Live validation against quota limits: `nohup python scripts/live_validate.py &`
retries both demo projects with rotating models and writes
`runs/live_validation_*.json` plus `runs/live_validation_summary.json`.

Operator scripts: `scripts/backup.sh [dest]` snapshots the databases and
evidence directories via `store.backup_all()`; `scripts/manage_user.py`
creates/lists users and resets passwords directly against the store —
required to bootstrap the first administrator account before the
`/auth/users` API is usable.

## HTTP API

```bash
uvicorn fieldproof.api:app --port 8000
```

| Endpoint | Purpose |
|---|---|
| `POST /auth/session` | Exchange `FIELDPROOF_API_KEY` for a bearer token (skipped when no key is set) |
| `POST /auth/login` | Individual login `{email, password}` → revocable session token |
| `POST /auth/logout` · `GET /auth/me` | Session management |
| `GET/POST /auth/users` · `PATCH /auth/users/{id}` | User administration (administrator role) |
| `POST /auth/users/{id}/credentials` · `GET /auth/credentials` · `POST /auth/credentials/{id}/decision` | Reviewer credential verification workflow |
| `GET /settings/llm-key` · `PUT/DELETE /settings/llm-key` · `POST /settings/llm-key/test` | BYOK Gemini key status/save/remove/connectivity (`audits.run`; keys Fernet-encrypted at rest, never returned) |
| `GET /healthz` | Liveness probe |
| `GET /readyz` | Readiness probe — DB access/writability, directories, config (503 when degraded) |
| `GET /glossary` | Professional terminology used in findings and reviews |
| `POST /projects` | Create a project (`{name, lat, lon, required_seasons, ...}`) |
| `GET /projects` | List projects |
| `POST /projects/{id}/files` | Upload evidence (multipart; accepts relative paths) |
| `POST /projects/{id}/runs?offline=true` | Start an audit (returns job id; `Idempotency-Key` header supported) |
| `GET /runs/{id}` | Status, check/execution statuses, awaiting-approval flag |
| `GET /runs/{id}/execution` | Append-only agent, tool, stage, decision and handoff trace (`audits.read`) |
| `GET /runs/{id}/claims/{claim_id}/history` | Claim assessment revisions, deterministic guardrails, adversarial review and permission-filtered evidence lineage (`audits.read`) |
| `GET /runs/{id}/findings` `/claims` `/actions` | Results |
| `GET /runs/{id}/source/{path}` | Original evidence file from the immutable audit snapshot (SHA-256 verified; `?row=N` for CSV/text previews) |
| `POST /runs/{id}/approval` | Submit `{decision, comment, acknowledge}` while paused — approver identity comes from the session |
| `POST /runs/{id}/cancel` | Cooperatively cancel a running audit (`audits.run`); preserves partial results, records the requester, releases the project slot. Audits awaiting approval must be approved/rejected instead |
| `POST /runs/{id}/reaudit` | Start a re-audit of the same project |
| `GET /runs/{id}/report` `/report.pdf` `/evidence.zip` | Report and evidence exports |
| `GET /demo/preflight` · `POST /demo/projects/{id}/reset` | Golden-path demo checks and synthetic-project cleanup |

The Agent Execution Observatory is documented in `docs/AGENT_EXECUTION_OBSERVATORY.md`. It reads append-only, privacy-conscious events from each audit run and can be opened from the Audit Execution page. Claim Deliberation and Evidence Lineage is documented in `docs/CLAIM_DELIBERATION.md`; expand an individual claim in Claim Review to inspect model revisions, deterministic guardrail interventions, adversarial decisions, authorised human review records and source lineage.

The audit worker blocks at the human-review step until `POST .../approval`
supplies a decision. Job records persist in `FIELDPROOF_OUTPUT/fieldproof.db`
and ADK sessions in `FIELDPROOF_OUTPUT/adk_sessions.db`, so after a restart an
audit paused at approval **resumes automatically**; an audit interrupted
mid-pipeline is marked `interrupted` — start a new audit or re-audit.

**Auth:** two identity types. Individual accounts (`POST /auth/login`) carry
user_id, role and credential status — review decisions, evidence requests,
remediation updates and approvals are attributed to the authenticated user
and a client-supplied reviewer name is ignored. The shared
`FIELDPROOF_API_KEY` remains for scripts/operators (`X-API-Key` header or
`POST /auth/session` bearer token) and maps to a service identity.
Roles: `administrator`, `project_manager`, `ecologist_reviewer`,
`read_only_auditor` — enforced server-side in `fieldproof/auth/permissions.py`.
Credential-gated actions (`findings.review`, `audits.approve`) additionally
require `credentials_status == "verified"`, recorded by an administrator via
the credentials endpoints. Recording remediation progress is a separate,
ungated `remediation.update` permission so project managers can track work
without holding ecological review rights. Separation of duties: the user who started an
audit cannot approve it unless `FIELDPROOF_ALLOW_SELF_APPROVAL=1` (the
approval is then flagged as a recorded exception). Every protected route
enforces its permission server-side; the service identity gets the
operational set but can never review findings or approve audits.
Precise ecological coordinates (observation points, coordinate-bearing
source files, precise PDF flags, evidence ZIPs) require the additional
`evidence.precise_locations` permission — administrators always, verified
ecologist reviewers only, never project managers or read-only auditors;
other callers see coordinates coarsened to ~1 km. `GET /methodology`
exposes the rulebook scope, sidecar-backed verification status and
assessment limitation shown persistently in the UI and reports.
Rulebook professional sign-off is recorded by an administrator via
`POST /rulebooks/{module_id}/verification` (permission `rulebooks.verify`,
never granted to the service identity); each audit snapshots the rulebook
and its verification state at run creation, and reports render from that
snapshot. When `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL=1`,
final approval of runs whose methodology is not professionally verified
is blocked (reject is never gated). See `ops/DEPLOY.md` for the sign-off
workflow.

**Production:** set `FIELDPROOF_ENV=production` — the app refuses to start
without a strong `FIELDPROOF_API_KEY` (≥32 chars), a distinct
`FIELDPROOF_TOKEN_SECRET` (≥32 chars, `openssl rand -hex 32`) and explicit
`FIELDPROOF_CORS` origins (no wildcards). One active audit per project is
enforced atomically in SQLite; uploads use create-or-fail writes; the
SQLite store runs in WAL mode with `store.backup_all()` /
`store.restore_db()` for online backups.

Rate limits: `FIELDPROOF_RATE_LIMIT` / `FIELDPROOF_UPLOAD_RATE_LIMIT`
requests/min per IP. Run exactly ONE uvicorn worker — audit jobs are
in-process threads.

## Frontend (React dashboard)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api -> :8000
npm run build      # production bundle in frontend/dist
```

The UI covers project creation, evidence upload (including whole-folder
upload), audit execution, findings, claim review, human approval, re-audit and
the Markdown report. When `FIELDPROOF_API_KEY` is set, the app asks for the key
once and stores the returned session token — the key is never bundled.

## Deployment

```bash
docker compose up -d --build     # backend :8000, frontend :8080
```

`docker-compose.yml` runs the FastAPI backend (`Dockerfile.backend`) and an
nginx-served frontend (`frontend/Dockerfile` + `frontend/nginx.conf`, which
proxies `/api/` to the backend). Both share the `fieldproof-data` volume
mounted at `/data` (`FIELDPROOF_PROJECTS=/data/projects`,
`FIELDPROOF_OUTPUT=/data/runs`), so projects, evidence and the SQLite job /
ADK session stores survive container restarts. Set `FIELDPROOF_API_KEY` and `FIELDPROOF_CORS` (your public origin) in `.env` — see
`.env.example`. Live audits need a Gemini credential: each user can add
their own key under Settings → AI provider key (stored encrypted
server-side), or an administrator can set the deployment-wide key; an
optional `GOOGLE_API_KEY` env var remains as a fallback. For production set `FIELDPROOF_ENV=production` and
`FIELDPROOF_TOKEN_SECRET`; the backend port is not published publicly —
nginx proxies `/api/` to it over the internal Docker network. For a
non-Docker host, serve `frontend/dist` behind any static host or reverse
proxy that forwards `/api/` to the backend, and set `FIELDPROOF_CORS`
accordingly.

## Project folder format

A project is a folder inside `FIELDPROOF_PROJECTS` containing:

- `project.json` — `{name, lat, lon, timezone, as_of, required_seasons}`
- `report.md|txt|pdf|docx` — the report under audit (set `"report_file"` if ambiguous)
- `surveys.csv` — one row per NBW visit:
  `id, survey_date, timezone, arrival_time, stationary_observation_start,
  stationary_observation_end, walk_start, walk_end, method, equipment, surveyor,
  competence_notes, weather_start_{temp_c,wind_ms,rain_mm},
  weather_end_{temp_c,wind_ms,rain_mm}, weather_notes, route_notes,
  acoustic_notes, deviation_notes`
- `observations.csv` — `id, survey_id, species, datetime, lat, lon,
  uncertainty_m, photo`
- `weather.csv` (optional) — start/end weather per visit; common aliases such
  as `survey_id`, `phase`, `temp_c`, `wind_ms`, `rain_mm` and `weather_start_*`
  column names are recognised and merged onto `surveys.csv`
- `boundary.geojson` (aliases such as `site_boundary.geojson` are accepted),
  `survey_tracks.geojson`, `planned_route.geojson`,
  `habitats.geojson` (optional but recommended)
- `photos/` (optional)

Times are local to the survey `timezone` (default `Europe/London`, DST-aware).
Missing timestamps become `cannot assess` findings, never silent passes.

## What the checks do

- **Timing** — arrival before sunset; documented stationary observation; walking
  not before 30 min after sunset (up to ~60 min is a review indicator, adjustable
  with justification); end time; chronology; weather at start/end; season effort
  vs `required_seasons`; ≥21-day visit spacing as a review indicator; survey age
  as professional judgement, never an automatic expiry.
- **Geography** — GeoJSON validation, planned-vs-recorded route comparison in a
  metric CRS, track gaps, observation coordinates and boundary checks
  (`covers()`, not `contains()`), habitat polygons without nearby tracks.
  No invented coverage percentage.
- **Methodology** — required survey documentation plus report-level checks for
  design, background, surveyor competence, acoustic analysis, time-stamped
  narrative, species ID level and limitations.
- **Integrity** — duplicate records/IDs (original IDs preserved in separate
  namespaces), broken survey/report references, chronology, missing photos,
  unusable coordinates, unrecognised taxa, cross-file inconsistencies.

Every finding and verdict must cite evidence IDs that resolve to stored records;
unknown IDs are rejected. Finding IDs (`F-*`) are audit outputs, not evidence —
when a verdict cites one it is resolved to the underlying source records, and
uncitable finding IDs are rejected. Absolute species-absence claims can never be
marked `supported` — non-detection is not proof of absence.

## Layout

- `workflow.py` — ADK graph, review loop, approval, code limits on verdicts
- `agents.py` — the eight agents · `tools.py` — read-only agent tools
- `checks.py` — deterministic checks · `rules.yaml` — sourced rulebook
- `ingest.py`, `store.py`, `report.py`, `schemas.py`, `offline.py`, `cli.py`, `api.py`

## Limits

- Offline mode verdicts are scripted placeholders; it proves plumbing only.
- With a real model, report text and records are sent to Google — use synthetic
  or public data only.
- The rulebook encodes BCT guidance; a qualified ecologist must verify it before
  real use (`verified_by`/`verified_at` in `rules.yaml` are intentionally null).
  Software can enforce that a sign-off record exists and matches the deployed
  file's SHA-256, but it cannot establish scientific correctness — only the
  ecologist's signed review can.
- GBIF lookups are off by default (`FIELDPROOF_GBIF=1` to enable) and are
  supplementary context only.
- Re-audit compares against the last run a reviewer approved or rejected.
- The API persists jobs and ADK sessions on disk; run a single uvicorn worker.
  Audits paused at approval resume after a restart; audits interrupted
  mid-pipeline are marked `interrupted` and must be re-run.
- React dashboard: `cd frontend && npm run dev` (see above).


## Agent Reliability Lab

FieldProof includes a local deterministic failure-injection lab for bounded
provider retries, timeouts, terminal quota/auth/billing errors, circuit breaking
and safe degradation. See [`docs/RELIABILITY_LAB.md`](docs/RELIABILITY_LAB.md) and run
`python scripts/agent_failure_lab.py --scenario rate_limit_recovery`. The fault
injector is available only through the local CLI/test workflow factory, not the
HTTP API.

## Reproducible Evaluation Harness

Run the eight core synthetic scenarios with the offline scripted model:

```bash
python evaluate.py
python evaluate.py --iterations 2
python evaluate.py --scenarios all --iterations 1  # also includes corrected control
python evaluate.py --scenarios clean,flawed,absence,inject --live --iterations 1
```

Results are written as timestamped JSON and Markdown reports under
`runs/evaluations/` by default. Each evaluation uses an isolated temporary
project tree and SQLite store; it does not alter existing projects or audit
history. The benchmark never auto-approves a run. See [`docs/EVALUATION.md`](docs/EVALUATION.md)
for scenario definitions, invariant meanings, metrics, limitations and the
difference between offline software-behaviour checks and live Gemini runs.

## Judge walkthrough and technical documents

For hackathon submission packaging — product story, model/API disclosure,
evaluation summary, known limitations (including the `CLEAN-001` open item)
and the screenshot checklist — see [`SUBMISSION.md`](SUBMISSION.md).

See [`docs/WORKSTREAM_5.md`](docs/WORKSTREAM_5.md) for the exact changes and acceptance procedure for the final UI/documentation/demo workstream.

For a local-first presentation, open `http://localhost:8080` and sign in,
then work directly in the real application: Projects → open or create a
project → Evidence → Audit → Findings → Claims → Review → Reports.
Verify backend readiness via `GET /readyz` before recording. See
[`docs/JUDGE_WALKTHROUGH.md`](docs/JUDGE_WALKTHROUGH.md) for the recording
script and known limitations, and [`docs/LOCAL_DEMO.md`](docs/LOCAL_DEMO.md)
for local setup and run instructions.

Architecture and agent details:

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, state, trust boundaries
  and audit lifecycle.
- [`docs/AGENT_ORCHESTRATION.md`](docs/AGENT_ORCHESTRATION.md) — eight specialist agents,
  workflow sequence and decision boundaries.
- [`docs/AGENT_EXECUTION_OBSERVATORY.md`](docs/AGENT_EXECUTION_OBSERVATORY.md) — event
  model and observability API.
- [`docs/CLAIM_DELIBERATION.md`](docs/CLAIM_DELIBERATION.md) — assessment revisions,
  guardrails and evidence lineage.
- [`docs/RELIABILITY_LAB.md`](docs/RELIABILITY_LAB.md) — retry, circuit-breaker and
  safe-degradation policy.
- [`docs/EVALUATION.md`](docs/EVALUATION.md) — synthetic benchmark methodology and
  interpretation limits.
- [`docs/QUICKSTART.md`](docs/QUICKSTART.md) — shortest path to a running system.
- [`docs/BACKUP.md`](docs/BACKUP.md) — backup contents, verification, off-site
  encryption/checksums, scheduler and restore drills.
- [`docs/PRIVACY.md`](docs/PRIVACY.md) — sensitive-location handling, access
  tiers and data minimisation.
- [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) — audit pipeline, finding classes
  and rulebook sign-off governance.
- [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) — biodiversity reference
  sources, licence enforcement and refresh procedure.
- [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md) — direct dependency and
  external-service disclosure (summary: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)).
- [`SECURITY.md`](SECURITY.md) — vulnerability reporting and security posture.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — dev setup, test commands and ground rules.
- [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) — honest list of what this
  release does not do.

To generate a local package inventory (including npm lockfile transitive
packages and Python license metadata available in the active environment):

```bash
python scripts/generate_dependency_inventory.py \
  --output third_party_inventory.json
```

The inventory is an aid to license review, not a legal determination. Unknown
license metadata must be checked against the package's own LICENSE/NOTICE
files before redistribution.
