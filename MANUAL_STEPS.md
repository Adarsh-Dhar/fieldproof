# FieldProof — Manual Steps Guide

> **Status update:** the development plan has now been implemented in code —
> production fail-closed auth, atomic audit reservation, WAL/backups/
> `/readyz`, individual Argon2 accounts + sessions + RBAC + credential
> verification, authenticated review attribution, the immutable evidence
> source endpoint, rule titles + glossary, report provenance, and the
> golden-path demo preflight/reset. Operator scripts `scripts/backup.sh`
> and `scripts/manage_user.py` (first-admin bootstrap) are included.
> What remains below is genuinely manual: secrets, accounts, credentials
> verification, domain/DNS, and rehearsal.

Everything below is work that **cannot be done by the agent** — secrets, accounts,
domains, credentials, and real-world decisions. The development plan (phases 1–4)
is implemented in code; this document covers what you must do by hand to finish
each phase and reach pre-UI-testing readiness.

Legend: 🔴 blocking / 🟡 recommended / 🔵 demo & presentation

---

## Phase 0 — Before any code is merged

### 0.1 Decide the identity model (🔴 decision required)

The plan offers two paths for individual user accounts. **You must pick one** —
the code cannot choose for you:

- **Option A — Self-hosted accounts (staging/demo):** Argon2 password hashing +
  server-side revocable sessions in `fieldproof/auth/`. No external dependency,
  works offline. Acceptable for the golden-path demo and internal testing.
- **Option B — OIDC identity provider (production):** Keycloak, Authentik,
  Entra ID, Google Workspace, etc. More work up front; required if this goes to
  real clients.

**Your action:**
- [ ] Choose A or B (recommend: build A for the demo, design `sessions.py` so an
      OIDC backend can replace it later).
- [ ] If B: pick the provider, create the tenant/app registration, note the
      issuer URL, client ID and client secret. These go in `.env` — never in code.

### 0.2 Generate production secrets (🔴)

The agent will implement fail-closed production auth, but **you** must generate
the actual secret values:

```bash
# Generate a strong API key (shared secret for service-to-service/script access)
openssl rand -hex 32

# Generate a separate token-signing secret (session token HMAC)
openssl rand -hex 32
```

**Your action:**
- [ ] Run the two commands above.
- [ ] Paste both into `.env` as `FIELDPROOF_API_KEY` and
      `FIELDPROOF_TOKEN_SECRET` (do **not** reuse one for the other).
- [ ] Confirm `.env` is in `.gitignore` and never committed.
- [ ] Decide who holds a copy of these secrets (password manager, vault) and
      who is allowed to rotate them.

### 0.3 Model API key (🔴 for live-pipeline demo)

The golden-path demo needs the live Gemini pipeline, not offline scripts.

**Your action:**
- [ ] Ensure `GOOGLE_API_KEY` in `.env` is a **paid-tier / sufficiently-quota'd**
      key — free-tier Gemini keys hit rate limits mid-audit (~10–15 req/min) and
      will make a live demo unreliable.
- [ ] Verify quota headroom before demo day: run one full audit of
      `demo/projects/flawed` end-to-end and time it.
- [ ] Set `FIELDPROOF_AGENT_MIN_INTERVAL` in `.env` if pacing is needed
      (e.g. `4` seconds between agent calls).
- [ ] Keep `gemini_results*.json` as recorded offline fixtures only. Note:
      offline mode does **not** replay these files — `fieldproof/offline.py`
      uses a scripted `OfflineModel` with fixed text rules. The JSON files
      are excluded from evidence uploads (`uploadPlan.ts`) and are not an
      automatic fallback; label any offline output as scripted, never as a
      live AI judgement.

---

## Phase 1 — Reliability & security

### 1.1 Production environment configuration (🔴)

**Your action:**
- [ ] Decide where production runs (the compose stack, a VM, k8s, etc.).
- [ ] Set in `.env`:

  ```env
  FIELDPROOF_ENV=production
  FIELDPROOF_CORS=https://<your-real-domain>
  FIELDPROOF_VERSION=<release version>
  FIELDPROOF_BUILD_SHA=<git sha>
  ```

- [ ] Verify the app **refuses to start** in production without
      `FIELDPROOF_API_KEY` + `FIELDPROOF_TOKEN_SECRET` (this is a test you run,
      not code you write). Note: `.env` is read automatically by
      `docker compose` (`env_file`), but a **local** `uvicorn` run does not
      load `.env` — export the variables or prefix them inline as below:

  ```bash
  FIELDPROOF_ENV=production FIELDPROOF_API_KEY= FIELDPROOF_TOKEN_SECRET= \
    .venv/bin/python -m uvicorn fieldproof.api:app --port 8000   # expect startup failure
  ```

  Production also requires `FIELDPROOF_API_KEY` ≥ 32 chars and
  `FIELDPROOF_TOKEN_SECRET` ≥ 32 chars and **different** from the API key —
  `openssl rand -hex 32` (64 hex chars) satisfies this.

- [ ] Set `FIELDPROOF_CORS` to your real domain only — no wildcards.

### 1.2 Database backup schedule (🟡)

The backup routine is implemented: `store.backup_all(dest_dir)` uses the
SQLite backup API for `fieldproof.db` and `adk_sessions.db` and copies the
project-evidence and run-output directories into a timestamped folder.
`scripts/backup.sh` is a ready-made wrapper — **you** own the schedule,
the destination and the restore drill.

**Your action:**
- [ ] Decide backup destination (separate volume, S3, off-site) — pass it
      as the script's argument:

  ```bash
  ./scripts/backup.sh /mnt/backups/fieldproof
  ```

- [ ] Schedule it (cron / systemd timer / compose sidecar). Example cron:

  ```cron
  0 3 * * * cd /opt/fieldproof && ./scripts/backup.sh /mnt/backups/fieldproof >> /var/log/fieldproof-backup.log 2>&1
  ```

- [ ] For the Docker Compose deployment the script's default paths don't
  apply — run it inside the backend container instead (the `fieldproof-data`
  volume persists the backup):

  ```bash
  docker compose exec backend python -c \
    "from fieldproof import store; from pathlib import Path; \
     store.backup_all(Path('/data/backups'))"
  ```

- [ ] **Perform a real restore test** into a scratch directory and confirm
  project history and review events survive. A backup that has never been
  restored is not a backup. Restore uses the same backup API in reverse:

  ```bash
  .venv/bin/python - <<'EOF'
  from pathlib import Path
  from fieldproof import store
  b = Path("backups/fieldproof-backup-<STAMP>")
  store.restore_db(b / "fieldproof.db", Path("/tmp/restore-check/fieldproof.db"))
  store.restore_db(b / "adk_sessions.db", Path("/tmp/restore-check/adk_sessions.db"))
  print("restored; verify with sqlite3 /tmp/restore-check/fieldproof.db 'PRAGMA quick_check;'")
  EOF
  ```

- [ ] Document the restore procedure in your runbook (commands + expected output).

### 1.3 Docker network hardening (🟡)

`docker-compose.yml` already keeps the backend off the host network — only
nginx publishes `8080:80`; the backend port is commented out with a
localhost-only binding (`127.0.0.1:8000:8000`) left as a debugging option.

**Your action:**
- [ ] After redeploy, verify `curl http://<host>:8000/healthz` from **outside**
      the docker network fails, while `http://<host>:8080/api/healthz` (via
      nginx) works.
- [ ] If you run scripts against the API from the host, exec them inside the
      backend container instead (`docker compose exec backend python ...`).

### 1.4 Structured logging / monitoring (🟡)

**Your action:**
- [ ] Decide where logs go (stdout → your log aggregator, or a file you rotate).
- [ ] If you have uptime monitoring, point it at `/readyz` (not `/healthz` —
      readiness fails on degraded state, liveness shouldn't).
- [ ] Set log retention policy.

---

## Phase 2 — Professional usability

### 2.1 Sensitive coordinates policy (🔴 decision required)

**Current behaviour (verify it matches your policy):**

- PDF exports (`GET /runs/{id}/report.pdf`) **exclude** precise observation
  coordinates by default. They are included only when the caller explicitly
  passes `include_precise_observation_locations=true` — the Report page has
  an "Include precise observation locations" checkbox for this. Any user
  with `reports.export` permission can tick it; there is currently **no
  role-based gate** on that flag.
- The evidence-snapshot source endpoint and evidence ZIP serve original
  files (which contain coordinates) to any authenticated user with
  `evidence.read` — no per-role coordinate masking exists in the API.

**Your action:**
- [ ] Decide whether explicit opt-in on export is sufficient, or whether
      coordinate access should be restricted by role (e.g. only
      `ecologist_reviewer`/`administrator`). If role-gating is required it
      is **new development**, not configuration — raise it before UI testing.
- [ ] Decide who may tick the "precise locations" box on exports.
- [ ] Confirm this is consistent with your clients' data-protection
      obligations (see 5.2 below) — exact bat roost locations are sensitive.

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

- [ ] For Option A (self-hosted): create each account with
      `scripts/manage_user.py` (below), hand out initial credentials via a
      secure channel. **Note:** the app does NOT force a password change on
      first login — passwords must be ≥ 12 characters and are stored as
      Argon2id hashes. If you need forced rotation, change passwords via
      `set-password` after first login and treat the initial credential as
      single-use.

  ```bash
  # Bootstrap the FIRST administrator (the /auth/users API requires an
  # existing admin, so the first account can only be created this way):
  .venv/bin/python scripts/manage_user.py create \
      --name "Ada Admin" --email ada@example.com --role administrator

  # Subsequent accounts can be created the same way, or by an admin via
  # POST /auth/users / the frontend once logged in:
  .venv/bin/python scripts/manage_user.py list
  .venv/bin/python scripts/manage_user.py set-password someone@example.com
  ```

  Inside Docker: `docker compose exec backend python scripts/manage_user.py ...`
  (the script honours `FIELDPROOF_OUTPUT`, so it hits the same database).

- [ ] For Option B (OIDC): create the accounts/groups in your IdP and map
      groups → FieldProof roles.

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
  audits. (The shared API-key/service identity bypasses RBAC — it is a
  trusted operator channel, not a person's identity.)

### 3.3 Separation-of-duties exception policy (🔴 decision required)

The plan blocks a project preparer from approving their own audit **unless an
explicit, recorded exception policy permits it.** This is implemented:
approval returns 403 when the approver is the user who started the audit,
unless `FIELDPROOF_ALLOW_SELF_APPROVAL=1` is set — and even then the approval
record is flagged `self_approval_exception: true`.

**Your action:**
- [ ] Decide whether exceptions are allowed at all (recommend: allowed only for
      the administrator, always recorded). If yes, set
      `FIELDPROOF_ALLOW_SELF_APPROVAL=1` in the deployment `.env` — it is a
      deployment-wide switch, there is no per-user grant.
- [ ] Write the policy down (who may grant, what must be recorded)
      so the exception trail is auditable.

### 3.4 Audit-trail governance (🟡)

**Your action:**
- [ ] Decide retention period for review events and audit runs.
- [ ] Decide who can export the full review history (probably admin +
      auditor roles only).
- [ ] Confirm append-only review events are covered by your backup schedule
      (Phase 1.2) — losing review history defeats the purpose.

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
| `GOOGLE_API_KEY` | `.env`, Google Cloud console | you |
| `FIELDPROOF_API_KEY` | `.env`, deployment env | you |
| `FIELDPROOF_TOKEN_SECRET` | `.env`, deployment env | you |
| OIDC client secret (if Option B) | IdP console + `.env` | you |
| DB backups | backup destination | you |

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
- [ ] Decide deployment target and who performs deploys.
- [ ] If using a container registry, create the repo and credentials.
- [ ] Update `README.md` deploy instructions with the real domain and env vars.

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

- [ ] 0.2 Secrets generated and stored safely
- [ ] 0.3 Live-model quota verified with a full rehearsal audit
- [ ] 1.1 `.env` has `FIELDPROOF_ENV=production` values for the target deploy
- [ ] 1.2 One backup **restored successfully** at least once
- [ ] 3.1 All demo/user accounts created with correct roles
- [ ] 3.2 At least one reviewer credential actually verified by you
- [ ] 4.1 Full golden path rehearsed live, end to end
- [ ] 5.2 Coordinate/data-protection decision documented
