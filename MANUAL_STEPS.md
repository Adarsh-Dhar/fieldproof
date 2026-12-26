# FieldProof — Manual Steps Guide

> **Status update:** the development plan has now been implemented in code —
> production fail-closed auth, atomic audit reservation, WAL/backups/
> `/readyz`, individual Argon2 accounts + sessions + RBAC + credential
> verification, authenticated review attribution, the immutable evidence
> source endpoint, rule titles + glossary, report provenance, and the
> golden-path demo preflight/reset. Operator scripts `scripts/backup.sh`
> and `scripts/manage_user.py` (first-admin bootstrap) are included.
> What remains below is genuinely manual: accounts, credentials
> verification, deployment dashboards, and rehearsal.
>
> **Decisions so far:** secrets generated (`.env` + Render env vars);
> identity = **Auth0 SSO** (implemented — `ops/AUTH0.md`) with
> self-hosted Argon2 accounts as fallback; deployment = Render backend +
> Vercel frontend; backups **required** — tooling implemented and a
> restore drill verified (§1.2); Docker hardening verified (§1.3).

Everything below is work that **cannot be done by the agent** — accounts,
credentials, dashboard configuration, and real-world decisions. The
development plan (phases 1–4) is implemented in code; this document covers
what you must do by hand to finish each phase and reach pre-UI-testing
readiness.

Legend: 🔴 blocking / 🟡 recommended / 🔵 demo & presentation

---

## Phase 1 — Reliability & security

### 1.1 Production environment configuration (🔴)

**Decided:** backend on **Render**, frontend on **Vercel**.

- `render.yaml` (repo root) is a Render Blueprint for the backend — Python
  web service, persistent disk at `/data`, `FIELDPROOF_ENV=production`.
- `ops/DEPLOY.md` has the step-by-step for both platforms, including the
  env vars to set in each dashboard.

**Your action (dashboard work — cannot be done from the repo):**
- [ ] Render → New → Blueprint → this repo; fill in the `sync: false`
      env vars (`FIELDPROOF_API_KEY`, `FIELDPROOF_TOKEN_SECRET`,
      `GOOGLE_API_KEY`, `FIELDPROOF_CORS`).
- [ ] Vercel → import repo, Root Directory `frontend`, env
      `VITE_API_URL=https://<render-service>.onrender.com`.
- [ ] After the Vercel URL is known, set `FIELDPROOF_CORS` on Render to
      that exact origin and restart the backend.
- [ ] Run the post-deploy checks in `ops/DEPLOY.md` §3.

Production still requires `FIELDPROOF_API_KEY` ≥ 32 chars and
`FIELDPROOF_TOKEN_SECRET` ≥ 32 chars and **different** from the API key —
the generated `openssl rand -hex 32` values satisfy this. To verify the
fail-closed behaviour locally:

```bash
FIELDPROOF_ENV=production FIELDPROOF_API_KEY= FIELDPROOF_TOKEN_SECRET= \
  .venv/bin/python -m uvicorn fieldproof.api:app --port 8000   # expect startup failure
```

### 1.2 Database backup schedule (🔴) — REQUIRED before real client evidence

**Decision (reversed):** backups are now required. On Render the SQLite
stores and evidence live on the service's persistent disk — if the disk
or service is lost, project history, review events and uploaded evidence
are gone. `store.backup_all` and `scripts/backup.sh` are ready; a real
backup + restore was verified on 2026-12-26 (integrity_check ok; all
record kinds — findings, claims, reviews, agent errors, user accounts —
survived restore into a scratch directory).

**Your action:**
- [ ] Decide backup destination (separate volume, S3, or Render's
      persistent-disk snapshot feature). The backup must live OUTSIDE the
      application's own persistent disk.
- [ ] Run a backup and schedule it. Example cron on a host with repo
      access:

  ```cron
  0 3 * * * cd /opt/fieldproof && ./scripts/backup.sh /mnt/backups/fieldproof >> /var/log/fieldproof-backup.log 2>&1
  ```

  On Render there is no shell cron — either run `scripts/backup.sh`
  from CI/a scheduled job with the Render disk mounted, or enable
  Render disk snapshots and copy `runs/fieldproof.db` +
  `demo/projects` off-box weekly.

- [ ] For the Docker Compose deployment the script's default paths don't
  apply — run it inside the backend container instead (the
  `fieldproof-data` volume persists the backup):

  ```bash
  docker compose exec backend python -c \
    "from fieldproof import store; from pathlib import Path; \
     store.backup_all(Path('/data/backups'))"
  ```

- [ ] **Re-verify a restore after the first scheduled backup** into a
  scratch directory and confirm project history and review events
  survive. A backup that has never been restored is not a backup.
  Restore uses the same backup API in reverse:

  ```bash
  .venv/bin/python - <<'EOF'
  from pathlib import Path
  from fieldproof import store
  b = Path("backups/fieldproof-backup-<STAMP>")
  store.restore_db(b / "fieldproof.db", Path("/tmp/restore-check/fieldproof.db"))
  store.restore_db(b / "adk_sessions.db", Path("/tmp/restore-check/adk_sessions.db"))
  print("restored; verify with sqlite3 /tmp/restore-check/fieldproof.db 'PRAGMA integrity_check;'")
  EOF
  ```

- [ ] Document the restore procedure in your runbook (commands + expected output).

### 1.3 Docker network hardening (🟡) — done

Verified: only nginx publishes a port (`8080:80`); the backend is
reachable solely over the internal compose network. Not applicable to
the Render/Vercel deployment — Render exposes only the web service's
HTTP port, and the SPA calls the API directly with bearer auth.

### 1.4 Structured logging / monitoring (🟡)

Runbook created: **`ops/LOGGING.md`** covers Render log streams,
`/readyz` vs `/healthz` uptime monitoring, and retention.

**Your action:**
- [ ] In Render, decide whether dashboard logs are enough or add a Log
      Stream to an aggregator (see `ops/LOGGING.md`).
- [ ] Point uptime monitoring at `https://<service>.onrender.com/readyz`
      with a ≥60 s timeout (Render cold starts).
- [ ] Set the log retention policy per `ops/LOGGING.md`.

---

## Phase 2 — Professional usability

### 2.1 Sensitive coordinates policy (✅ implemented — verify it matches your policy)

**Current behaviour (enforced by the backend, not just hidden in the UI):**

- A new `evidence.precise_locations` permission gates exact observation
  coordinates. Administrators always have it; ecologist reviewers get it
  only while their professional credentials are `verified`; project
  managers and read-only auditors never do.
- The Evidence Map, traceability graph, report text and PDF coarsen
  observation coordinates to a ~1 km grid for callers without the
  permission; site/habitat information stays visible.
- `include_precise_observation_locations=true` on the PDF endpoint is
  rejected with 403 for callers lacking the permission — the checkbox
  alone is not sufficient.
- The evidence-snapshot `/source/` endpoint inspects files for coordinates
  before serving: CSV/JSON/GeoJSON/TXT are scanned as text; PDF text and
  embedded images, DOCX text and embedded media, GPX/KML/KMZ XML and image
  EXIF GPS metadata (JPEG/PNG/TIFF/WebP) are extracted and checked. Image
  *pixels* are also OCR-inspected for burned-in coordinates — this needs
  the `tesseract-ocr` system package (included in `Dockerfile.backend`;
  Render's native Python runtime cannot install it, so on Render all
  raster images stay restricted to precise-location holders unless you
  deploy the Docker image or accept the restriction). Any file or
  embedded payload that cannot be parsed — unknown binary formats,
  corrupt files, malformed EXIF/CSV/JSON, undecodable images — is treated
  as coordinate-bearing and withheld from callers without the permission;
  ordinary evidence files are unaffected.
- Every sensitive read — precise map/trace views, unredacted evidence
  records, coordinate-bearing source files, evidence ZIP exports — is
  recorded as an `access_event` in the run's audit store.
- `GET /runs/{id}/evidence.zip` requires `evidence.export` (not granted
  to read-only auditors) AND `evidence.precise_locations`, because the
  archive ships original coordinate-bearing files verbatim; it includes a
  `FIELDPROOF_EVIDENCE_MANIFEST.json` with per-file SHA-256 hashes.

**Your action:**
- [ ] Confirm this default policy matches your clients' data-protection
      obligations (exact bat roost locations are sensitive). To widen or
      narrow it, edit `ROLE_PERMISSIONS` in `fieldproof/auth/permissions.py`.
- [ ] Record sensitive-data access decisions in your own runbook. The API
      writes `access_event` records (actor, action, file/evidence id) for
      every precise-location access, denial and export — review them
      periodically alongside the review events.

### 2.2 Professional review of terminology (🟡)

The agent adds the glossary and rule titles, but **you** should sanity-check
that the language matches how ecologists actually talk:

- [ ] Have a domain expert (or yourself, if you are one) review the glossary
      terms: evidence integrity, completeness, coverage gaps, unsupported vs.
      contradicted claims, disposition, resolution, re-audit verification.
- [ ] Approve the human-readable titles/explanations added to
      `fieldproof/rules.yaml`.

### 2.3 Report branding & disclaimers (🟡)

**Your action:**
- [ ] Provide the company/org name, logo (if any), report footer text and the
      exact "not a regulatory certification" disclaimer wording you want in
      PDFs.
- [ ] Decide the report reference-number format (e.g.
      `FP-2026-<project>-<seq>`) so numbers are meaningful to clients.

---

## Phase 3 — Authenticated human oversight

### 3.1 Create the real user accounts (🔴)

The agent builds the user/role/credential system. **You** create the actual
people:

- [ ] List everyone who needs access and assign a role:

  | Person | Role |
  |---|---|
  | You / ops lead | `administrator` |
  | Project lead | `project_manager` |
  | Reviewing ecologist | `ecologist_reviewer` |
  | External auditor / observer | `read_only_auditor` |

- [ ] Auth0 SSO is implemented (`fieldproof/auth/auth0.py` + SPA login).
      Follow `ops/AUTH0.md` to create the tenant app + API and set the
      three `FIELDPROOF_AUTH0_*` env vars on Render. Users are
      **auto-provisioned on first SSO login** (role from the
      `https://fieldproof/role` claim, else `read_only_auditor`).
- [ ] Assign each person's real role in the app after first login
      (admin → users), and verify ecologist credentials per §3.2.
- [ ] Self-hosted accounts remain available as a fallback — create them
      with `scripts/manage_user.py` if needed (on Render, run via the
      service shell; the script honours `FIELDPROOF_OUTPUT`, which is
      `/data/runs` there):

  ```bash
  python scripts/manage_user.py create \
      --name "Ada Admin" --email ada@example.com --role administrator
  python scripts/manage_user.py list
  python scripts/manage_user.py set-password someone@example.com
  ```

  Locally: `.venv/bin/python scripts/manage_user.py ...`.

### 3.2 Verify professional credentials (🔴 — cannot be automated)

This is the core governance step. The system records verification; **a human
must actually check the qualification.**

**Your action (as administrator):**
- [ ] For each `ecologist_reviewer`: collect professional registration details
      (e.g. CIEEM membership number, relevant society register).
- [ ] Actually verify each registration against the issuing body's register.
- [ ] Record the decision in the app (status: verified / rejected / expired)
      with date and your admin identity.
- [ ] Set a review cadence for credential expiry (e.g. annual re-check) and a
      calendar reminder — the system can flag `expired` but someone must act.

  **Enforcement note:** credential gating is real, not cosmetic — for
  individual user sessions, `findings.review` and `audits.approve` return
  **403** unless `credentials_status == "verified"`. A reviewer account left
  at `unverified`/`submitted` cannot record finding decisions or approve
  audits. New accounts can never be created already-verified — the
  credential submission + administrator decision workflow is the only
  route to `verified`. (The shared API-key/service identity is
  permission-restricted like everyone else: it cannot manage users,
  review findings, approve audits, record remediation progress or reach
  precise locations.)

  **Permission note:** recording remediation progress uses a separate
  `remediation.update` permission held by project managers and reviewers
  — it is not credential-gated, because tracking remediation work is
  operational, not an ecological finding decision. `findings.review`
  (confirm/dispute/resolve decisions) remains restricted to verified
  ecologist reviewers.

### 3.3 Separation-of-duties exception policy (🔴 decision required)

The plan blocks a project preparer from approving their own audit **unless an
explicit, recorded exception policy permits it.** This is implemented:
approval returns 403 when the approver is the user who started the audit,
unless `FIELDPROOF_ALLOW_SELF_APPROVAL=1` is set — and even then the approval
record is flagged `self_approval_exception: true`.

**Your action:**
- [ ] Decide whether exceptions are allowed at all (recommend: allowed only for
      the administrator, always recorded). If yes, set
      `FIELDPROOF_ALLOW_SELF_APPROVAL=1` as a Render env var (it is already
      `"0"` in `render.yaml`) — it is a deployment-wide switch, there is no
      per-user grant.
- [ ] Write the policy down (who may grant, what must be recorded)
      so the exception trail is auditable.

### 3.4 Audit-trail governance (🟡)

**Your action:**
- [ ] Decide retention period for review events and audit runs.
- [ ] Decide who can export the full review history (probably admin +
      auditor roles only).
- [ ] Note: backups are required and tooling is ready (§1.2), but no
      off-box backup is scheduled yet — review events, audit runs and
      uploaded evidence currently exist only on the Render disk. Schedule
      `scripts/backup.sh` (or Render disk snapshots + off-box copy) before
      real client data lands.

---

## Phase 4 — Golden-path demonstration

### 4.1 Pre-demo verification (🔵 — do this the day before)

**Your action:**
- [ ] Run the full golden path once yourself, start to finish, **live**:

  1. Provision the flawed scenario — `POST /demo/projects {"scenario":"flawed"}`
     (or the Demo mode page) creates a uniquely-named `demo_flawed_<suffix>`
     project; it never touches the packaged `demo/projects/flawed` fixture.
  2. Run readiness → initial audit → evidence map → traceability → claim review.
  3. Log in as the reviewer account, record a finding decision + evidence request.
  4. Apply the correction pack (`POST /demo/projects/{project}/correct`,
     flawed synthetic demos only) → re-run readiness → second audit.
  5. Compare runs → approve → export PDF + evidence ZIP.

- [ ] Time the whole run; note where the slow steps are so you can narrate them.
- [ ] Confirm every expected problem in `flawed` is actually detected — if a
      planted flaw is missed, that's a real bug to fix before demo day, not a
      demo-script problem.
- [ ] Verify the demo-reset endpoint **only** touches synthetic projects:
      try resetting while a real project exists and confirm it's untouched.

### 4.2 Demo-day logistics (🔵)

**Your action:**
- [ ] Pre-warm: run one audit beforehand so model quotas/caches are warm.
- [ ] Have the offline scripted-output fallback ready but **labelled** as such —
      never present scripted output as a live AI judgement.
- [ ] Decide the presenter login: which account do you demo with? (Recommend a
      dedicated `ecologist_reviewer` demo account with **verified** credentials —
      enforced: review/approve return 403 for unverified reviewer sessions.)
- [ ] Prepare a second machine/tab with the evidence ZIP and PDF already
      exported from your rehearsal, in case live export fails on the day.
- [ ] Screen-record the rehearsal as backup.

### 4.3 Demo accounts & data hygiene (🔵)

- [ ] Use only synthetic demo data — never real client evidence in the demo
      project.
- [ ] After the demo, decide whether to keep or wipe the demo run data.
- [ ] If the demo environment is reachable by others, confirm auth is enabled
      (`FIELDPROOF_API_KEY` set) — an open demo instance is a liability.

---

## Cross-cutting manual items

### 5.1 Secrets & access inventory (🔴)

Maintain a list (password manager entry) of:

| Secret | Where it lives | Who can rotate |
|---|---|---|
| `GOOGLE_API_KEY` | `.env` (local), Render env vars, Google Cloud console | you |
| `FIELDPROOF_API_KEY` | `.env` (local), Render env vars | you |
| `FIELDPROOF_TOKEN_SECRET` | `.env` (local), Render env vars | you |
| Auth0 tenant domain / API identifier / SPA client ID | Auth0 console + Render env vars (all public values, no secret) | you |
| DB backups | `scripts/backup.sh` output location (TBD — see §1.2) | you |

### 5.2 Data protection & confidentiality (🔴 — legal, not code)

- [ ] Confirm handling of precise ecological coordinates complies with your
      obligations to clients and any applicable data-protection law (UK GDPR if
      UK-based). Exact bat roost locations are sensitive.
- [ ] Decide the data-processing terms shown to users (privacy notice in the
      app or terms page).
- [ ] If client data will be uploaded, agree retention/deletion terms **before**
      the first real project.

### 5.3 Release & deployment (🟡)

- [ ] Tag the release (`git tag vX.Y.Z`) once pre-UI checklist is green.
- [x] Deployment target decided: **Render** (backend, `render.yaml`) +
      **Vercel** (frontend, Root Directory `frontend`) — see `ops/DEPLOY.md`.
- [ ] No container registry needed — Render builds from the repo directly.
- [ ] Deploy instructions live in `ops/DEPLOY.md`; mirror the key steps
      into `README.md` if you want them in the repo front door.

### 5.4 Test coordination (🟡)

- [ ] The failure-recovery tests are automated (`tests/test_reliability_api.py`,
      24 tests covering the plan's restart/concurrency/approval/integrity
      scenarios) — but **you** must run them
      and review failures; don't take "tests pass" on faith for items like
      "server restart during human approval" — watch one run happen.
- [ ] When UI testing begins, you'll need real ecologist feedback: line up a
      reviewer willing to use the Review Workbench and tell you what's wrong.

---

## Quick checklist — minimum viable "done"

Before UI testing starts, these manual items are non-negotiable:

- [ ] 1.1 Render + Vercel deployed per `ops/DEPLOY.md`; `FIELDPROOF_CORS`
      set to the Vercel origin; post-deploy checks pass
- [ ] 3.1 All demo/user accounts created with correct roles
- [ ] 3.2 At least one reviewer credential actually verified by you
- [ ] 4.1 Full golden path rehearsed live, end to end
- [ ] 5.2 Coordinate/data-protection decision documented
