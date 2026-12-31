# FieldProof v0.1.0-beta — release notes

First public beta. FieldProof is an **evidence-audit pipeline** for
England night-time bat walkover (NBW) surveys: it extracts claims from
survey documents, verifies them against deterministic rulebook checks
and hashed evidence, runs adversarial review, and stops at a mandatory
human approval gate. It is not a regulatory certification and does not
replace a licensed ecologist.

## Highlights

- **Audit pipeline** — multi-agent extraction → deterministic checks →
  audit → adversarial review → remediation → human approve/reject, over
  FastAPI with a React/Vite SPA.
- **Evidence integrity** — SHA-256 evidence manifests; verdicts may only
  cite stored evidence; image uploads are scanned for burned-in
  coordinates and fail closed.
- **Rulebook governance** — BCT NBW rulebook with per-run SHA-256
  snapshots and a professional sign-off workflow; approval can require a
  verified rulebook.
- **RBAC + tenancy** — server-side permission matrix, optional workspace
  isolation, optional Auth0 SSO (verified-email enforced; FieldProof
  owns roles/credentials).
- **Biodiversity reference data** — licence-aware contextual lookups
  (GBIF, NBN, NE, EA, UKCEH, BTO, PTES, ARG UK) in a separate SQLite
  pack; never treated as project evidence.
- **Backups** — consistent SQLite snapshots, verification, encrypted
  off-site upload to S3 with remote size + SHA-256 verification, and an
  optional in-process scheduler (disabled in the hackathon blueprint;
  6 h when S3 is configured). Backups now include the reference pack's
  DB, inventory, manifests and licence metadata.
- **Evaluation harness** — offline/online invariant scoring with run
  IDs, model/provider, build SHA and degraded-state reporting.

## Upgrade / deploy notes

- See `docs/QUICKSTART.md` (local), `ops/DEPLOY.md` (Render + Vercel)
  and `docs/BACKUP.md` (backup/restore).
- Production env additions since earlier builds:
  `FIELDPROOF_BACKUP_INTERVAL_SECONDS` (`0` in `render.yaml` for the
  hackathon deploy; `21600` when S3 is configured), `FIELDPROOF_BACKUP_S3_*`,
  `FIELDPROOF_BACKUP_PASSPHRASE`, optional `FIELDPROOF_ENFORCE_TENANCY`,
  `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL` (`0` for the
  synthetic demo), `FIELDPROOF_REQUIRE_REFERENCE_DATA`.
- `render.yaml` is the production blueprint; it requires a persistent
  disk and `sync: false` secrets.

## Known limitations

See `KNOWN_LIMITATIONS.md` and `release/KNOWN_LIMITATIONS.md` — notably:
single-instance scheduler, manual rulebook sign-off required, reference
raw payloads not redistributed, live-model variability.

## Verification

This candidate was verified on the release commit with:

- `python -m compileall -q fieldproof scripts evaluation tests`
- `python -m pytest tests -q`
- `cd frontend && npm ci && npm test -- --run && npm run build`
- `docker compose config -q && docker compose build`
- `gitleaks git . --config .gitleaks.toml` (clean)

Exact counts are recorded in `TEST_REPORT.md` (release section) — only
results actually executed on this commit are reported there.
