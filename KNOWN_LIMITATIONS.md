# Known limitations — FieldProof v0.1.0-beta

This list is honest about what the release does **not** do. It is not a
compliance checklist; several items require operator action before
production use.

## Product scope

- **Evidence audit, not certification.** FieldProof checks whether survey
  claims are supported by submitted documents under the BCT *Bat Surveys
  for Professional Ecologists* (4th ed., amended 2024-03-25) rulebook. It
  does not certify ecological correctness, replace a licensed ecologist,
  or satisfy regulatory submission requirements by itself.
- **Rulebook sign-off is manual.** `meta.verification_status` becomes
  `verified` only after a real professional review is recorded via
  `POST /rulebooks/{module}/verification`. No sign-off exists in this
  repository and none is fabricated by tooling.
- **NBW is the only non-experimental module.** The certified rulebook
  scope is England NBW walkover surveys. Eleven further survey modules
  (GCN eDNA, reptiles, breeding birds, badgers, dormice, otters, water
  voles, butterfly transects, pollinators, freshwater fish and
  macroinvertebrates) are registered as **experimental prototypes** under
  `fieldproof/surveys/`: their rulebooks are
  `pending_ecologist_review`, they are disabled for new projects unless
  `FIELDPROOF_EXPERIMENTAL_MODULES=1`, and none encodes a complete
  ecological methodology. All eleven encode sourced guidance conditions
  and optional structured evidence schemas on top of evidence-integrity
  checks — e.g. GCN eDNA sampling window and laboratory QA (Natural
  England WC1067/NECR476), reptile refuge bedding and sunrise-relative
  timing (Froglife/ARC), breeding-bird playback and sunrise timing,
  badger territory mapping, dormouse handling events, otter sign ageing
  and holt checks, water vole bank habitat, butterfly transect sections,
  pollinator FIT patches, freshwater-fish electrofishing settings and
  macroinvertebrate sample effort — but encoded coverage is partial and
  `protocol_rules_encoded` is derived from actual rulebook coverage, so
  it reports `false` for every prototype module.
  All other protocol conditions remain explicitly not assessed.

## Live model behaviour

- Live audits depend on the configured Gemini provider: results vary
  with model version, quota and availability. Degraded provider states
  are surfaced (`degraded` flags, reliability summaries) — a degraded
  run is never reported as a clean success.
- Offline/scripted runs (`--offline`, evaluation harness offline mode)
  exercise plumbing and deterministic checks only; they are explicitly
  labelled offline and are not model-quality evidence.

## Biodiversity reference data

- Reference records are **contextual lookups**, never project survey
  evidence. Per-record licence classification is conservative:
  unrecognised licence text is `review_required` and blocked from
  commercial-use claims.
- Raw third-party payloads under `reference_data/raw/` are **not**
  redistributed in Git or backups; rebuild via
  `reference_data/download_sources.py` + `normalize_sources.py` +
  `import_into_sqlite.py`. Some sources require authenticated downloads
  or data requests (see `reference_data/source_inventory.csv` and
  `docs/DATA_SOURCES.md`).
- NBN Atlas lookups are location-specific and rate/terms-limited; the
  adapter is disabled unless `FIELDPROOF_NBN_ENABLED=1`.

## Operations

- **Single instance only** for scheduled backups — the in-process
  scheduler has no distributed lock. Do not scale the backend
  horizontally with `FIELDPROOF_BACKUP_INTERVAL_SECONDS > 0`.
- Scheduled backups require S3-compatible credentials
  (`AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` or equivalent) plus
  `FIELDPROOF_BACKUP_S3_BUCKET` and `FIELDPROOF_BACKUP_PASSPHRASE`.
  Backups on the same disk do not survive disk failure; keep the
  off-site path configured and run restore drills (`ops/DEPLOY.md`).
- Production requires a persistent disk (`/data`); without it, SQLite
  stores, uploads and backups are wiped on redeploy.
- Image coordinate scanning needs `tesseract-ocr` (present in
  `Dockerfile.backend`, absent on Render's native Python runtime); on
  hosts without it, raster evidence is withheld from callers lacking
  `evidence.precise_locations` — fail closed.
- Render free/starter services sleep when idle; first request after idle
  can take ~30–60 s.

## Evaluation harness

- The harness scores software invariants on synthetic fixtures; it does
  not measure ecological accuracy and issues no approvals. Live-mode
  results are not comparable across model versions.
