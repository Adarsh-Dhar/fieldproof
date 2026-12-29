# FieldProof — Render (backend) + Vercel (frontend) deployment

Architecture: Vite/React SPA on Vercel calls the FastAPI backend on Render
directly via `VITE_API_URL`. The backend runs in `FIELDPROOF_ENV=production`
mode — it refuses to start without strong, distinct `FIELDPROOF_API_KEY` /
`FIELDPROOF_TOKEN_SECRET` and an explicit `FIELDPROOF_CORS` origin.

## 1. Backend — Render

Option A (recommended): **Blueprint**

1. Push this repo to GitHub/GitLab.
2. Render dashboard → **New → Blueprint** → select the repo.
   `render.yaml` creates a Python web service `fieldproof-api` with a
   1 GB persistent disk mounted at `/data`.
3. Fill in the `sync: false` env vars when prompted (or later under
   service → Environment):

   | Var | Value |
   |---|---|
   | `FIELDPROOF_API_KEY` | `openssl rand -hex 32` output (≥32 chars) |
   | `FIELDPROOF_TOKEN_SECRET` | a *different* `openssl rand -hex 32` output |
   | `GOOGLE_API_KEY` | paid/quota'd Gemini key |
   | `FIELDPROOF_CORS` | `https://<your-app>.vercel.app` (exact origin) |
   | `FIELDPROOF_AUTH0_DOMAIN` / `_AUDIENCE` / `_CLIENT_ID` | optional — Auth0 SSO, see `ops/AUTH0.md` |

Option B: manual web service

- Runtime: Python 3.12 · Build: `pip install -r requirements.txt && pip install -r reference_data/requirements-optional.txt` ·
  Start: `uvicorn fieldproof.api:app --host 0.0.0.0 --port $PORT --workers 1`
- Health check path: `/healthz`
- Start command must include proxy-header support so per-IP rate limits
  see real client addresses, not the proxy's:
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
- **Image coordinate scanning:** the backend OCRs image pixels for
  burned-in coordinates and fails closed when it cannot — Render's native
  Python runtime has no `tesseract-ocr`, so on Render every raster image
  (and PDF/DOCX containing images) is withheld from callers without
  `evidence.precise_locations`. To allow OCR-clean images for those
  roles, deploy `Dockerfile.backend` (it installs `tesseract-ocr`) on a
  container host, or accept the restriction.

After deploy, verify:

```bash
curl https://<service>.onrender.com/healthz   # {"status":"ok",...}
curl https://<service>.onrender.com/readyz    # readiness incl. degraded state
```

## 2. Frontend — Vercel

1. Import the repo in Vercel. Set **Root Directory** to `frontend`.
2. Framework preset: **Vite** (auto-detected). Build command `pnpm build`
   or `npm run build`; output `dist`.
3. Environment variable (Production):

   | Var | Value |
   |---|---|
   | `VITE_API_URL` | `https://<service>.onrender.com` (no `/api` suffix — the backend serves routes at root) |

4. Deploy. The SPA fallback is handled by Vercel's Vite preset.

5. Copy the deployment URL (e.g. `https://fieldproof-zyrelix.vercel.app`)
   into `FIELDPROOF_CORS` on Render and redeploy/restart the backend —
   production CORS rejects unlisted origins.

## 3. Post-deploy checks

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
- Suggested cadence: database every 6 h, evidence/projects daily,
  before every migration and before major releases; monthly restore
  drill into a separate environment checking project/user/run counts,
  evidence hashes, approval history, session revocation and reports.
- Backups on the same disk do not survive disk failure — copy snapshots
  to external object storage on a schedule.

## Workspaces (tenant isolation)

FieldProof supports optional workspace isolation on top of RBAC:

- A workspace with **no membership records is open/shared** — existing
  single-consultancy deployments need no migration.
- Once an administrator records a membership (`PUT /tenancy/memberships`),
  the workspace becomes restricted: only active members can reach its
  projects and runs. Suspending the last member does NOT reopen it —
  delete the membership records to return a workspace to shared mode.
- The `administrator` role and the service/anonymous identities are
  trusted operators and bypass membership checks.
- Manage via `GET/POST /tenancy/workspaces`,
  `GET/PUT/DELETE /tenancy/memberships`,
  `PUT /tenancy/projects/{project}/workspace`, and `GET /tenancy/me`.
- Project listings, `/dashboard`, `/reports` and `/biodiversity/links`
  are automatically scoped to the caller's visible workspaces.

## Disk capacity

- The reference pack plus app data, uploads, run snapshots and backups
  share the persistent disk. Check before provisioning:
  `df -h /data && du -sh /data/reference_data/*`.
- `import_service.check_disk_headroom()` blocks reference imports when
  free space falls below `FIELDPROOF_REFERENCE_MIN_FREE_MB` (default
  2048 MiB). Monitor free space and alert at ~20% remaining.
- Do not delete raw source data or audit snapshots to free space without
  verifying provenance and retention requirements first.
