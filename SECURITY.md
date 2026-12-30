# Security policy

## Scope

FieldProof is an evidence-audit API and React SPA. It handles survey
evidence uploads, user accounts (password or Auth0 SSO), API keys and —
when configured — off-site encrypted backups. This document covers how to
report vulnerabilities and the security posture of the v0.1.0-beta
release.

## Reporting a vulnerability

Do **not** open a public issue for security vulnerabilities. Report them
privately to the repository owner via the contact channel listed in the
project README / `SUBMISSION.md`, including:

- affected component and version/commit,
- reproduction steps or proof of concept,
- impact assessment.

You can expect an acknowledgement within a few business days. Please do
not access, modify or exfiltrate data that is not yours while testing.

## Security posture

### Authentication and authorization

- Production mode **fails closed**: the API refuses to start without a
  strong `FIELDPROOF_API_KEY`, a distinct `FIELDPROOF_TOKEN_SECRET` and an
  explicit `FIELDPROOF_CORS` allowlist (`fieldproof/config.py`,
  `require_production_config()`).
- Two credential types: a shared service API key (server-to-server) and
  per-user accounts with Argon2 password hashing and signed session
  tokens. Both are verified on every request; the API key is never
  shipped to the browser — the SPA obtains a short-lived bearer token
  via `/auth/session` or `/auth/login`.
- Role-based access control is enforced server-side for every endpoint;
  the frontend never decides permissions. The permission matrix is
  covered by `tests/test_authorization_matrix.py`.
- Optional Auth0 SSO (RS256 JWTs verified against tenant JWKS). Auth0
  proves identity only; roles and professional-credential status stay in
  the FieldProof database. Externally provisioned accounts always start
  as `read_only_auditor`. See `ops/AUTH0.md`.
- Login and upload endpoints are rate-limited per client IP
  (`RateLimitMiddleware`); the ASGI server must be run with
  `--proxy-headers --forwarded-allow-ips=<trusted proxies>` so limits see
  real client addresses.

### Evidence integrity

- Every uploaded evidence file is hashed (SHA-256) and recorded in an
  evidence manifest; audit claims may only cite IDs that resolve through
  `store.lookup()` — citable evidence cannot be fabricated at runtime.
- Report figures are re-derived from stored evidence, not trusted from
  model output.
- Image uploads are scanned for burned-in GPS coordinates and withheld
  from callers lacking `evidence.precise_locations` permission when OCR
  cannot clear them (fail-closed).

### Data protection

- Exact survey coordinates are treated as sensitive personal data under
  UK GDPR / the bat-survey licence context. `fieldproof/geo_privacy.py`
  applies jitter/grid snapping for non-privileged viewers; access tiers
  are enforced per role.
- Project data is scoped by workspace when tenancy is enabled
  (`FIELDPROOF_ENFORCE_TENANCY=1`); see `ops/DEPLOY.md`.
- Secrets live only in environment variables / platform secret stores.
  `.env` is git-ignored; `.env.example` contains placeholders only. Run
  `gitleaks` (config: `.gitleaks.toml`) before every release — CI runs it
  on every pull request.

### Backups

- `scripts/backup.py` / `store.backup_all()` produce consistent snapshots
  using the SQLite online backup API — safe while the app is live.
- `scripts/backup_offsite.py` encrypts the snapshot with GPG AES256
  (passphrase via stdin, never on the command line) and verifies the
  remote object by HEAD size **and** streamed SHA-256 before deleting
  local artefacts. Same-size corruption is rejected.
- Scheduled backups run in-process (`scripts/backup_scheduler.py`) only
  when `FIELDPROOF_BACKUP_INTERVAL_SECONDS > 0`; a single backend
  instance is required (no distributed lock). Corrupt scheduler state is
  quarantined, never trusted.
- Restore only into a separate environment (`scripts/restore.py`); never
  over live paths.

### Dependency and secret hygiene

- Dependencies are pinned (`requirements.txt`, `frontend/package-lock.json`)
  and scanned in CI (`npm audit` informational, `gitleaks` blocking).
- No credentials, licences or professional sign-offs are fabricated by
  the codebase; the rulebook professional-verification workflow requires
  a real reviewer (`ops/DEPLOY.md` "Rulebook professional sign-off").

## Known limitations

See `KNOWN_LIMITATIONS.md` and `release/KNOWN_LIMITATIONS.md`.
