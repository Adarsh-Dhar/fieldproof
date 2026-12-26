# FieldProof — Manual Steps (Local Installation)

> Target: a fully local, production-like FieldProof at **http://localhost:8080**
> via Docker Compose. No Render, Vercel, Auth0 or cloud database.
>
> **Already done (by agent, verified):**
> - `.env` configured (`FIELDPROOF_ENV=production`, secrets, CORS, agent pacing)
> - `docker-compose.yml` hardened (frontend bound to `127.0.0.1:8080`,
>   `./local-backups:/backups` mounted)
> - Images built; `healthz`/`readyz` → 200; `/api/demo/preflight` → `ready: true`
> - Four accounts created and **sign-in verified working** (see §1)
> - First backup taken and SQLite `integrity_check` → `ok`
> - Backend 350 tests, frontend 180 tests, production build — all passing
> - Local fixes deployed: `VITE_API_URL` empty-string crash, misleading
>   "session expired" login error, stale token sent to public auth
>   endpoints, `/auth/me` password-hash leak
> - **Permission-aware UI**: actions are now hidden/disabled per role
>   (`projects.manage`, `audits.run`) instead of failing at submit
> - **Project-creation bug fixed**: workspace refetches the project
>   directory before declaring "not found" — `manager-p-1` and `p-1`
>   already exist
>
> Legend: 🔴 blocking / 🟡 recommended / 🔵 demo & presentation
>
> Run all `docker compose` commands from the **project root**
> (`/Users/adarsh/Documents/fieldproof-zyrelix`), not `frontend/`.

---

## 1. Accounts & sign-in ✅ done

Accounts exist and login is verified. Passwords (save them in a password
manager):

| Email | Role | Password |
|---|---|---|
| `admin@fieldproof.test` | administrator | `Fp-Admin-Local-2026!xK9` |
| `manager@fieldproof.test` | project_manager | `Fp-Manager-Local-2026!mQ2` |
| `ecologist@fieldproof.test` | ecologist_reviewer | `Fp-Reviewer-Local-2026!rT7` |
| `auditor@fieldproof.test` | read_only_auditor | `Fp-Auditor-Local-2026!aZ4` |

- [x] Sign-in works for all four roles.
- [ ] Use a **separate browser profile or private window** per role when
      testing permissions — the app keeps one session in `localStorage`.
      Sign out between role switches.

To create more accounts later:

```bash
docker compose exec backend python scripts/manage_user.py create \
  --name "Full Name" --email person@example.com --role <role> \
  --password '<min 12 chars>'
docker compose exec backend python scripts/manage_user.py list
```

Valid roles: `administrator`, `project_manager`, `ecologist_reviewer`,
`read_only_auditor`.

---

## 2. Credential verification workflow 🔴

The reviewer account starts `credentials=unverified` and **cannot** review
findings or approve audits until verified — enforced (403), and the UI now
hides those actions too.

- [ ] Sign in as `ecologist@fieldproof.test` → **Settings → Professional
      credentials** → submit credential details.
- [ ] Sign in as `admin@fieldproof.test` → open the submitted credentials →
      approve or reject.
- [ ] Confirm reviewer now shows `credentials=verified` (Settings or
      `docker compose exec backend python scripts/manage_user.py list`).
- [ ] For real sign-off: check the registration against the actual
      professional body's register first. For pure local software testing,
      use a clearly-marked **QA-only** verification record on synthetic
      data — never represent it as a real qualification or reuse it for
      client work.

---

## 3. Permissions spot-check 🔴

Use separate sessions per role. The UI now reflects permissions — verify
the backend agrees:

| Action | Manager | Verified reviewer | Auditor |
|---|---|---|---|
| Create project | Yes | Yes* | No |
| Upload evidence | Yes | Yes* | No |
| Start audit | Yes | Yes* | No |
| Review findings | No | Yes (verified only) | No |
| Approve audit | No | Yes (verified only) | No |
| View permitted reports | Yes | Yes | Yes |
| Precise observation coordinates | No | Yes (verified only) | No |

*Reviewer has `projects.read` only for project creation paths in practice —
use the manager account for the golden path.

- [ ] As `auditor`: confirm no "New project" button, `/new` shows a notice,
      upload/audit controls are disabled, map coordinates are coarsened
      (~1 km), evidence ZIP export is denied.
- [ ] As `ecologist` **before** credential verification: confirm review /
      approve actions are unavailable (403).
- [ ] As `manager`: confirm you can create/upload/audit but cannot review
      findings or approve.

---

## 4. Golden path 🔴 — the main acceptance test

Two demo projects already exist (`demo_flawed_3137e3af`,
`demo_flawed_6d067193`) — you can reuse one or create a fresh flawed
project. Follow this order:

1. **Demo Mode → flawed project** exists or create a new one
   (Willowmere / flawed scenario).
2. **Evidence quality/readiness** — inspect missing files, invalid
   references, warnings.
3. **Run initial audit** as `manager@fieldproof.test` (live Gemini mode —
   `GOOGLE_API_KEY` is set; audit calls go to Google's API; agents are
   paced ~6 s apart so a run takes several minutes).
4. **Inspect claims & findings** — open a contradicted claim, view its
   original document evidence.
5. **Inspect the map** — observations, coverage gaps, linked findings.
6. **Traceability** — follow a claim back to CSV/PDF evidence + SHA-256.
7. **Human review** — as the verified `ecologist@fieldproof.test`: record
   a finding decision and submit an evidence request.
8. **Approve first audit** as the reviewer → becomes the baseline.
   (Approver ≠ audit starter — `FIELDPROOF_ALLOW_SELF_APPROVAL=0` — so the
   reviewer approves the manager's run.)
9. **Apply corrected evidence** — Demo Mode → "Apply corrected evidence
   pack" on the flawed project.
10. **Re-check readiness** — confirm the evidence manifest changed.
11. **Run re-audit** as manager → **review and approve** as reviewer.
12. **Compare runs** — resolved / still open / needs review.
13. **Export deliverables** — PDF, Markdown, original-evidence ZIP.

- [ ] Resolve every genuine failure in **Demo Mode → Preflight**
      (`http://localhost:8080/api/demo/preflight` currently reports
      `ready: true`).
- [ ] If a planted flaw in `flawed` is **not** detected, that's a real
      bug — report it, don't work around it.

---

## 5. Backups 🔴 — before any real client data

Backups mount at `./local-backups/` on your Mac.

- [x] First backup verified (`fieldproof-backup-20261226T071623Z`,
      integrity `ok`).
- [ ] **Take a fresh backup now** — the first one predates your accounts
      and demo projects:

```bash
docker compose exec backend python -c \
  "from pathlib import Path; from fieldproof import store; print(store.backup_all(Path('/backups')))"
```

- [ ] **Restore drill** into a scratch location (never over live data):

```bash
docker compose exec backend python - <<'EOF'
from pathlib import Path
from fieldproof import store
b = sorted(Path('/backups').glob('fieldproof-backup-*'))[-1]
print(store.restore_db(b / 'fieldproof.db', Path('/tmp/restore-check/fieldproof.db')))
EOF
```

- [ ] Set a cadence — e.g. weekly, or before/after each audit (command
      above).
- [ ] When real client data arrives: copy backups to a **separate physical
      drive** (same-disk folder ≠ disk-failure protection) and enable
      FileVault/full-disk encryption on this Mac.

---

## 6. AI mode decision 🟡

- **Live Gemini (current):** audit requests send project evidence to
  Google's Gemini API using `GOOGLE_API_KEY` in `.env`. Required for
  genuine eight-agent pipeline validation — keep this for the golden path.
- **Offline:** comment out `GOOGLE_API_KEY` in `.env` and
  `docker compose up -d` for a fully local scripted demonstration —
  validates UI/lifecycle only, not real AI assessment. Label it as such.

---

## 7. Optional: development mode 🟡

For code changes, run without Docker:

```bash
source .venv/bin/activate
uvicorn fieldproof.api:app --reload --port 8000   # terminal 1
cd frontend && npm run dev                         # terminal 2 → :5173
```

For this, widen CORS in `.env`:

```env
FIELDPROOF_CORS=http://localhost:8080,http://localhost:5173,http://127.0.0.1:5173
```

then `docker compose up -d` to restart the backend. Keep **Docker Compose
at :8080 for final acceptance tests**.

---

## 8. Housekeeping 🟡

- [ ] `docker compose down` to stop (safe — volume persists).
      **Never** `docker compose down -v` — that deletes all app data.
- [ ] Commit the local fixes when ready:
      `Dockerfile.backend` (HTTPS apt sources), `docker-compose.yml`,
      `.gitignore`, `frontend/Dockerfile`, `frontend/src/api/client.ts`,
      `frontend/src/auth0.ts`, `frontend/src/App.tsx`,
      `frontend/src/context/AuthContext.tsx`,
      `frontend/src/context/ProjectSelectionContext.tsx`,
      `frontend/src/context/selectionContext.ts`,
      `frontend/src/api/selectionFallback.ts`,
      `frontend/src/components/Sidebar.tsx`,
      `frontend/src/layouts/ProjectLayout.tsx`,
      `frontend/src/pages/{NewProject,Overview,Projects,DemoMode,AuditExecution,ReAudit,EvidenceUpload}.tsx`,
      `fieldproof/api.py`, `frontend/package-lock.json`.
      (`.env` stays untracked.)
- [ ] Data-protection check before real client evidence: precise ecological
      coordinates are sensitive — confirm handling meets your obligations.

---

## Quick checklist — minimum viable "done"

- [x] §1 All four accounts created; sign-in verified
- [ ] §2 Reviewer credential submitted + admin decision recorded
- [ ] §3 Permissions matrix verified across the roles (UI now reflects it)
- [ ] §4 Golden path completed end-to-end with exports downloaded
- [ ] §5 Fresh backup taken + restore drill done + cadence set
- [ ] §8 Local fixes committed

## 9. Judge-facing presentation (local) 🟡

- [ ] Open `http://localhost:8080/#/presentation` and refresh preflight.
- [ ] Verify the page labels Live Gemini versus Offline scripted mode.
- [ ] Provision/restore a server-marked synthetic demo project.
- [ ] Follow the timed walkthrough and use actual audit/run IDs.
- [ ] Capture the latest evaluation reports and inspect the known `CLEAN-001`
      live positive-control finding before describing benchmark results.
- [ ] Record the walkthrough using `JUDGE_WALKTHROUGH.md`.
- [ ] Keep API keys, passwords, tokens, client data and restricted precise
      coordinates out of the recording.
- [ ] Export the PDF report and evidence ZIP from the final run.
