# FieldProof — Logging & Monitoring

Deployment: FastAPI backend on Render, React SPA on Vercel.

## Backend logs (Render)

- Render streams stdout/stderr per service in the dashboard
  (**service → Logs**) and via `render logs` if the CLI is installed.
- The app logs to stdout (`uvicorn` access/error logs + application
  logging). There is no file logging inside the container — Render
  retains recent logs in the dashboard.
- For longer retention or alerting, add a **Log Stream** (Render
  dashboard → service → Settings → Log Streams) forwarding to your
  aggregator (e.g. Better Stack, Datadog, Axiom). Render's built-in log
  retention is short — treat the stream destination as the system of
  record.
- Never log secrets: `FIELDPROOF_API_KEY`, `FIELDPROOF_TOKEN_SECRET`,
  `GOOGLE_API_KEY` must stay out of log output. If a secret ever
  appears in logs, rotate it immediately (`openssl rand -hex 32`).

## Uptime monitoring

- Point your monitor (UptimeRobot, Better Stack, Cronitor, etc.) at:

  | Endpoint | Purpose | Expected |
  |---|---|---|
  | `GET /healthz` | liveness — process is up | 200, always |
  | `GET /readyz` | readiness — DB writable, deps OK | 200 when healthy; 503/degraded when not |

- Monitor **`/readyz`** for alerting: it fails on degraded state
  (unwritable store, missing dirs). Keep `/healthz` for a separate
  "is it up at all" check or load-balancer-style probes.
- Note Render cold starts: free/starter services sleep when idle, so a
  monitor will see the first request take ~30–60 s. Set the monitor
  timeout accordingly (≥ 60 s) or expect false alerts after idle periods.

## Frontend (Vercel)

- Vercel serves build/runtime logs under **Deployments → function/
  edge logs**; the SPA itself is static, so there is little to monitor
  beyond availability (Vercel status + your uptime check on the site URL).
- API errors surface in the browser as `ApiError`s; there is no client
  error reporting wired in — add one (e.g. Sentry) if needed.

## Error monitoring (required for production)

Ship backend exceptions and operational failures to an error tracker
(Sentry or equivalent). Wire it at the ASGI/exception boundary so it
captures:

- unhandled backend exceptions and failed audit runs
- provider quota exhaustion / agent circuit-breaker trips
- database errors (store quick_check failures, locked DBs)
- failed report exports and failed evidence-integrity checks
- failed backups and failed restores
- authentication/session failures and denied sensitive-data access
  (`coordinate_source_denied`, `biodiversity_precise_access` anomalies)

**Never send to the tracker:** API secrets, passwords, session tokens,
full confidential source documents, or precise ecological coordinates
beyond what the audit record already stores server-side. Configure
`before_send` scrubbing for `Authorization` headers and request bodies.

## Retention policy

- Render dashboard logs: retained briefly by Render — rely on the log
  stream destination for anything longer-term.
- Audit/review data retention is a product decision tracked in
  MANUAL_STEPS.md §3.4 — it is independent of log retention.
- Set a review cadence (e.g. quarterly) to confirm the log stream is
  still delivering and alerts still fire.
