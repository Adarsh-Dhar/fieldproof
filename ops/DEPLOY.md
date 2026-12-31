# FieldProof — Railway (backend) + Vercel (frontend) deployment

Architecture: Vite/React SPA on Vercel calls the FastAPI backend on Railway
directly via `VITE_API_URL`. The production backend is
`https://fieldproof-production-f5859b56.up.railway.app` with a Railway
volume mounted at `/data` (`railway volume add -m /data`) and
`FIELDPROOF_OUTPUT=/data/runs`, `FIELDPROOF_PROJECTS=/data/projects`.
Without the volume every redeploy wipes the SQLite store and uploads —
the service previously ran with the ephemeral defaults (`runs/`,
`demo/projects`) and lost all data on each deploy. The backend runs
in `FIELDPROOF_ENV=production`
mode — it refuses to start without strong, distinct `FIELDPROOF_API_KEY` /
`FIELDPROOF_TOKEN_SECRET` and an explicit `FIELDPROOF_CORS` origin.

## 1. Backend — Render

Option A (recommended): **Blueprint**

1. Push this repo to GitHub/GitLab.
2. Render dashboard → **New → Blueprint** → select the repo.
   `render.yaml` creates a Docker web service `fieldproof-api` from
   `Dockerfile.backend` with a 5 GB persistent disk mounted at `/data`.
   The image includes `tesseract-ocr`, so image coordinate scanning works
   for callers with precise-location permission.
3. Fill in the `sync: false` env vars when prompted (or later under
   service → Environment):

   | Var | Value |
   |---|---|
   | `FIELDPROOF_API_KEY` | `openssl rand -hex 32` output (≥32 chars) |
   | `FIELDPROOF_TOKEN_SECRET` | a *different* `openssl rand -hex 32` output |
   | `GOOGLE_API_KEY` | optional deployment-wide Gemini fallback — users can also add personal keys in Settings → AI provider key (BYOK, encrypted at rest) |
   | `FIELDPROOF_CORS` | preconfigured in `render.yaml` as `https://fieldproof-mu.vercel.app` — change it there if the Vercel domain changes |
   | `FIELDPROOF_AUTH0_DOMAIN` / `_AUDIENCE` / `_CLIENT_ID` | optional — Auth0 SSO, see `ops/AUTH0.md` |

Option B: manual web service

- Runtime: Docker via `Dockerfile.backend` (recommended — it installs
  `tesseract-ocr`). A native Python 3.12 service also works, but image
  coordinate scanning will fail closed without the Tesseract binary.
- Native Python fallback: Build `pip install -r requirements.txt && pip install -r reference_data/requirements-optional.txt` ·
  Start `uvicorn fieldproof.api:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"`
- Health check path: `/healthz`
- For the native Python fallback, the start command must include
  proxy-header support so per-IP rate limits see real client addresses,
  not the proxy's:
  `uvicorn fieldproof.api:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"`
  (safe when the platform proxy is the only ingress; tighten the allowlist
  if the service is reachable directly). `render.yaml` and
  `Dockerfile.backend` already carry these flags.
- Add a **persistent disk** (paid plans only) mounted at `/data`, and set
  `FIELDPROOF_OUTPUT=/data/runs`, `FIELDPROOF_PROJECTS=/data/projects`.
  Without the disk, SQLite stores and uploaded evidence are wiped on
  every redeploy — do not run production on the free tier.
- **Biodiversity reference data:** `render.yaml` mounts the pack under
  `/data/reference_data` and provisions a 5 GB disk because the populated
  reference pack needs ~3 GB for raw downloads, normalized CSV/JSONL and the
  SQLite DB. After deploy, run the bootstrap inside the service shell or a
  one-off job: `python reference_data/bootstrap_reference_data.py
  --nbn-lat <lat> --nbn-lon <lon> --nbn-max-records 3000 --accept-nbn-terms`.
  The optional NBN adapter is location-specific; omit it for a national-only
  reference DB.
  For the Railway deployment (500 MB volume), keep the large imported
  reference corpus in Turso instead of the volume: set
  `FIELDPROOF_REFERENCE_DB_MODE=turso`, `TURSO_DATABASE_URL` and a
  read-only `TURSO_AUTH_TOKEN`. The backend then queries Turso directly;
  Railway still stores only operational app data. `local` mode remains the
  default for development and disk-backed deployments. After importing,
  run `python scripts/compare_reference_db.py --local
  reference_data/fieldproof_reference_data.sqlite` to verify schemas,
  dataset IDs and record counts against Turso before switching modes.
  Then build the search indexes — without them, free-text and
  unindexed-equality queries scan all ~720k remote rows and take
  minutes:

      TURSO_AUTH_TOKEN=<read-write-token> python \
          scripts/build_reference_search_index.py \
          --remote-url libsql://<db>.<org>.turso.io

  This creates the `extref_text_fts` trigram FTS5 index used for
  scientific/common-name, taxon-group and provider substring search,
  plus btree indexes for equality filters. The app uses them
automatically when present and falls back to LIKE scans on databases
  without them (fine locally, too slow remotely).
- **Image coordinate scanning:** the backend OCRs image pixels for
  burned-in coordinates and fails closed when it cannot. The Render
  blueprint uses `Dockerfile.backend`, which installs `tesseract-ocr`, so
  OCR-clean images remain available to precise-location holders. If you
  deploy the native Python runtime manually instead, every raster image
  (and PDF/DOCX containing images) is withheld from callers without
  `evidence.precise_locations`.

After deploy, verify:

```bash
curl https://<service>.onrender.com/healthz   # {"status":"ok",...}
curl https://<service>.onrender.com/readyz    # readiness incl. degraded state
```

## 2. Frontend — Vercel

1. Import the repo in Vercel. Set **Root Directory** to `frontend`.
2. Framework preset: **Vite** (auto-detected). Install command `npm ci`;
   build command `npm run build`; output `dist`.
3. Environment variable (Production):

   | Var | Value |
   |---|---|
   | `VITE_API_URL` | optional — already committed in `frontend/.env.production` as `https://fieldproof-production-f5859b56.up.railway.app` (no `/api` suffix — the backend serves routes at root). Override here only if the backend URL changes |

4. Deploy. SPA fallback for nested routes is handled by
   `frontend/vercel.json` (rewrites all paths to `index.html`).

5. The production frontend URL is `https://fieldproof-mu.vercel.app`.
   `FIELDPROOF_CORS` on the backend must list exactly that origin — on
   Railway set it under service → Variables (the `render.yaml` value
   applies only if the Render blueprint is used instead). Production CORS
   rejects unlisted origins.

## First-boot account bootstrap

A fresh deployment has an empty user store, and `/auth/users` requires an
existing administrator — so the first accounts can only be created via
`FIELDPROOF_BOOTSTRAP_USERS`, a JSON array of
`{"full_name", "email", "password", "role"}` read once at startup
(`fieldproof/auth/users.py::bootstrap_users_from_env`). It runs **only**
while the user store is completely empty: once any account exists it is a
no-op, so the variable can never add accounts to a live deployment. Set
it under service → Variables, deploy, verify sign-in, then delete the
variable. New accounts always start `credentials_status: unverified` — an
administrator must verify the ecologist reviewer's credentials before
`findings.review` / `audits.approve` / precise locations work.

## Post-deploy checks

- [ ] Open the Vercel URL → sign in (service key via `/auth/session`, or
      user login) → Projects list loads.
- [ ] Browser devtools: API calls go to the Render origin with an
      `Authorization: Bearer` header; no CORS errors.
- [ ] `GET /healthz` on Render returns ok; `/readyz` returns ready.
- [ ] Upload a small evidence file to a demo project and confirm it
      persists across a backend restart (validates the disk mount).

## Notes

- Auth: with `FIELDPROOF_API_KEY` set, all API routes require a bearer
  token minted via `POST /auth/session` (service key) or `/auth/login`
  (user accounts). The key itself is never shipped to the browser.
- Cold starts: Render free/starter services sleep when idle; the first
  request after idle can take ~30–60 s. For demos, keep the service warm
  or use a higher plan.
- Uploads: Vercel serverless functions are not involved — uploads go
  straight to Render, so the 50 MB `FIELDPROOF_MAX_FILE_MB` limit applies
  end-to-end.

## Backup & restore

- `scripts/backup.py [dest]` — consistent snapshot via `store.backup_all`
  (SQLite backup API + evidence/run trees). Set
  `FIELDPROOF_BACKUP_PASSPHRASE` to emit an AES256-encrypted `.tar.gpg`,
  and `FIELDPROOF_BACKUP_RETENTION` to prune old snapshots.
- `scripts/verify_backup.py <dir>` — quick_check both databases and
  re-verify every evidence-manifest SHA-256. A backup is only successful
  once this passes.
- `scripts/restore.py <dir> [target]` — restore into a SEPARATE
  directory/environment (`--verify-only` runs verification without
  writing). Never restore over live paths.
- `scripts/backup_offsite.py` — encrypted snapshot → S3-compatible
  bucket, verified by remote object existence, size AND streamed
  SHA-256 (ETags are not trusted; same-size corruption is rejected).
  Env: `FIELDPROOF_BACKUP_S3_BUCKET`, `_S3_PREFIX`,
  `_S3_ENDPOINT_URL`, `FIELDPROOF_BACKUP_PASSPHRASE`,
  `FIELDPROOF_BACKUP_RETENTION`, plus standard AWS credentials
  (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`)
  or the endpoint's own credential mechanism. Requires
  `requirements-ops.txt`.
- Backups include the biodiversity reference pack when
  `FIELDPROOF_REFERENCE_DATA_DIR` is populated: the reference SQLite DB
  (via the SQLite backup API), `source_inventory.csv`, `sources.json`,
  `reports/` (dataset manifests, acquisition status, licence/access
  ledger) and `schemas/`. Raw third-party payloads under `raw/` are
  deliberately excluded — redistribution rights are not established for
  every source; rebuild them per `docs/DATA_SOURCES.md`. On restore,
  point `FIELDPROOF_REFERENCE_DATA_DIR` at the restored
  `reference_data/` tree and re-run `reference_data/validate_pack.py`.
- Scheduled backups: the API process runs `scripts/backup_scheduler.py`
  when `FIELDPROOF_BACKUP_INTERVAL_SECONDS` > 0. `render.yaml` currently
  sets `0` for the hackathon deployment because no S3 bucket/passphrase
  is configured; set `21600` (6 h, retry 900 s, state in
  `/data/backup_state.json`) only after `FIELDPROOF_BACKUP_S3_BUCKET` and
  `FIELDPROOF_BACKUP_PASSPHRASE` are configured. It backs up
  immediately on first start, retries failures, and refuses intervals
  under 1 h. Single instance only — there is no distributed lock, so do
  not scale the backend horizontally while it is enabled. Startup fails
  if the interval is set without the S3 bucket/passphrase env vars.
- Suggested cadence: database every 6 h, evidence/projects daily,
  before every migration and before major releases; monthly restore
  drill into a separate environment checking project/user/run counts,
  evidence hashes, approval history, session revocation and reports.
- Backups on the same disk do not survive disk failure — the off-site
  scheduler above covers this; keep `FIELDPROOF_BACKUP_S3_*` secrets set
  and run a restore drill to prove they work.

## Workspaces (tenant isolation)

FieldProof supports optional workspace isolation on top of RBAC:

- A workspace with **no membership records is open/shared** — existing
  single-consultancy deployments need no migration.
- Once an administrator records a membership (`PUT /tenancy/memberships`),
  the workspace becomes restricted: only active members can reach its
  projects and runs. Suspending the last member does NOT reopen it —
  delete the membership records to return a workspace to shared mode.
- The `administrator` role is a trusted operator and bypasses membership
  checks. Non-user identities (shared API key, anonymous development
  identity) bypass membership checks ONLY while
  `FIELDPROOF_ENFORCE_TENANCY` is unset; with enforcement on they must
  hold explicit workspace membership like any other caller.
- `FIELDPROOF_ENFORCE_TENANCY=1` additionally makes `/readyz` fail while
  any project lacks a workspace assignment or its workspace lacks active
  memberships — provision every workspace/membership first (it is
  commented out in `render.yaml` for single-consultancy deployments).
- Manage via `GET/POST /tenancy/workspaces`,
  `GET/PUT/DELETE /tenancy/memberships`,
  `PUT /tenancy/projects/{project}/workspace`, and `GET /tenancy/me`.
- Project listings, `/dashboard`, `/reports` and `/biodiversity/links`
  are automatically scoped to the caller's visible workspaces.

## Rulebook professional sign-off

FieldProof never marks a rulebook professionally verified by itself. The
flow is:

1. A qualified ecologist reviews the deployed rulebook YAML and signs a
   review document.
2. An administrator sets `meta.verification_status: verified` in that
   YAML (only after the real review — never to make tests pass).
3. The administrator records the sign-off via
   `POST /rulebooks/{module_id}/verification` (permission
   `rulebooks.verify`; the shared API key is excluded). The server
   computes the rulebook SHA-256 and stamps `recorded_by` from the
   session. The sidecar persists in `FIELDPROOF_RULEBOOK_SIGNOFF_DIR`
   across deployments.
4. `GET /methodology` reports the live sidecar-backed status.

Every audit snapshots the rulebook + verification state at run creation
(`meta.rulebook_snapshot`); reports render from the snapshot, so later
rulebook edits cannot rewrite history. Runs without a snapshot report
`not_snapshotted`.

`FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL` is set to `0` in
`render.yaml` for the synthetic hackathon demo because the bundled NBW
rulebook is pending professional review; `reject` is never gated and
human credential checks still apply. Set it to `1` for a verified
production rulebook.

## Reference-data readiness

`FIELDPROOF_REQUIRE_REFERENCE_DATA=1` makes `/readyz` fail unless the
reference DB exists, passes `PRAGMA quick_check`, and has registered
datasets plus at least one record. It is commented out in `render.yaml`:
enable it only after `reference_data/bootstrap_reference_data.py` and
`validate_pack.py` succeed against `/data/reference_data`. This is a
technical check — it does not prove collection comprehensiveness or
commercial reusability.

## Disk capacity

- The reference pack plus app data, uploads, run snapshots and backups
  share the persistent disk. Check before provisioning:
  `df -h /data && du -sh /data/reference_data/*`.
- `import_service.check_disk_headroom()` blocks reference imports when
  free space falls below `FIELDPROOF_REFERENCE_MIN_FREE_MB` (default
  2048 MiB). Monitor free space and alert at ~20% remaining.
- Do not delete raw source data or audit snapshots to free space without
  verifying provenance and retention requirements first.
