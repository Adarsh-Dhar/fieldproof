# Changelog

All notable changes to FieldProof are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
semver. This project is in beta — APIs and rulebook semantics may change
between minor versions.

## [Unreleased]

### Added

- Eleven non-NBW survey modules now accept optional structured evidence
  tables (badger territory mapping, bird playback events, butterfly
  transect sections, dormouse handling events, fish electrofishing
  settings, GCN eDNA subsamples and lab QC, macroinvertebrate sample
  effort, otter sign assessments and holt checks, pollinator FIT patches,
  water vole bank habitat assessments, reptile/bird sunrise-relative
  visit timing) with deterministic link, chronology, vocabulary and
  numeric checks; provisional thresholds emit review-required findings.
- Versioned local taxonomy snapshot (`fieldproof/surveys/data/
  taxa_snapshot.json`) behind `surveys/taxonomy.py`.
- Per-module expectation manifest (`tests/surveys/expectations.yaml`)
  and assertion checks in `scripts/evaluate_modules.py` (non-zero exit
  on failures).
- `scripts/audit_thresholds.py` provisional-threshold audit;
  `rulebooks.validate_rulebook` now verifies `code_ref`/`test_ref`
  resolve; `protocol_rules_encoded` derived from rulebook coverage.

## [0.1.0-beta] — unreleased

First public beta release candidate. Consolidates the evidence-audit
pipeline, hardened ops surface and biodiversity reference-data pack.

### Added

- Multi-agent audit pipeline (extract → deterministic checks → auditor →
  adversarial review → remediation → human approval gate) over FastAPI,
  with a React/Vite SPA.
- Deterministic rulebook checks (`fieldproof/rules.yaml`) covering BCT
  NBW survey methodology; AI findings reported separately and never
  merged into deterministic results.
- Rulebook professional sign-off workflow (`POST /rulebooks/{module}/
  verification`) with SHA-256 snapshotting per run; optional
  `FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL` gate.
- Evidence integrity: SHA-256 evidence manifests, citation resolution
  restricted to stored evidence, fail-closed coordinate scanning for
  image uploads.
- Optional workspace tenancy (`FIELDPROOF_ENFORCE_TENANCY`) and
  role-based access control with a tested authorization matrix.
- Optional Auth0 SSO (SPA/PKCE, RS256 JWKS verification, verified-email
  requirement); FieldProof retains roles and credential verification.
- Biodiversity reference-data pack (`reference_data/`): GBIF, NBN Atlas,
  Natural England, EA, UKCEH, BTO, PTES and ARG UK sources behind a
  per-record licence/attribution model (`fieldproof/biodiversity/`).
- Backup & recovery: `scripts/backup.py`, `scripts/verify_backup.py`,
  `scripts/restore.py`, encrypted off-site upload to S3-compatible
  storage (`scripts/backup_offsite.py`) with remote size + streamed
  SHA-256 verification, and an in-process scheduler
  (`scripts/backup_scheduler.py`, ≥1 h interval, corrupt-state
  quarantine). Backups now include the reference-data pack (DB via the
  SQLite backup API plus inventory, manifests, acquisition status and
  licence metadata; raw third-party payloads excluded).
- Offline evaluation harness (`evaluation/harness.py`) scoring pipeline
  invariants (incl. CLEAN-001 deterministic-only semantics) with run
  IDs, model/provider, build SHA and degraded-state reporting.
- CI workflow (`.github/workflows/ci.yml`): backend pytest + compileall,
  frontend vitest + production build, gitleaks secret scanning.
- Documentation: `README.md`, `docs/ARCHITECTURE.md`, `ops/DEPLOY.md`,
  `ops/AUTH0.md`, `docs/EVALUATION.md`, `docs/BACKUP.md`,
  `docs/PRIVACY.md`, `docs/METHODOLOGY.md`, `docs/DATA_SOURCES.md`,
  `SECURITY.md`, `CONTRIBUTING.md`, `KNOWN_LIMITATIONS.md`,
  `THIRD_PARTY_NOTICES.md`.
- Experimental survey modules (all `pending_ecologist_review`, gated
  behind `FIELDPROOF_EXPERIMENTAL_MODULES`): GCN pond eDNA, reptile
  presence/absence, breeding bird site survey, badger sett survey,
  dormice nest-tube survey, otter survey, water vole survey, butterfly
  transect survey, pollinator survey, freshwater fish survey and
  freshwater macroinvertebrate survey. Modules encode evidence-
  traceability checks only — no ecological thresholds — and share the
  `fieldproof/surveys/prototype.py` builder plus per-module rulebooks.
- `scripts/evaluate_modules.py`: per-module evaluation over the
  synthetic packs reporting rule coverage, findings by status,
  verdicts and citation validity (software behaviour only).

### Security

- Production startup fails closed without strong secrets and an explicit
  CORS allowlist.
- Per-IP rate limiting on login/upload/general endpoints.
- Scheduled backups refuse to run without S3 bucket + passphrase and
  never treat unreadable/corrupt scheduler state as success.
- gitleaks clean (GBIF public dataset-key UUIDs allowlisted via
  `.gitleaks.toml`).

### Known issues

See `KNOWN_LIMITATIONS.md` / `release/KNOWN_LIMITATIONS.md`.
