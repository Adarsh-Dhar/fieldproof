# Backup, verification and restore

FieldProof keeps four kinds of persistent state: the document store
(`fieldproof.db`), ADK session state (`adk_sessions.db`), project
evidence/runs trees, and — when configured — the biodiversity reference
pack. All of it is covered by the backup tooling.

## What a backup contains

`scripts/backup.py` → `store.backup_all()` writes a timestamped
`fieldproof-backup-<UTC>/` directory:

| Path | Contents | Method |
|---|---|---|
| `fieldproof.db` | All runs, claims, findings, users, jobs, tenancy | SQLite online backup API (safe live) |
| `adk_sessions.db` | Agent session state (when present) | SQLite backup API |
| `projects/` | Uploaded evidence + per-project files | File copy (immutable once written) |
| `runs/` | Run snapshots, reports, evidence manifests | File copy |
| `reference_data/` | Reference SQLite DB, `source_inventory.csv`, `sources.json`, `reports/` (acquisition status, manifests, access ledger), `schemas/`, `reference_data_backup_manifest.json` | SQLite backup API + file copy |

The reference pack's `raw/` third-party payloads are **intentionally
excluded** — redistribution rights are not established for every source.
The manifests record provenance; rebuild raw data with
`reference_data/download_sources.py --all-open`,
`normalize_sources.py` and `import_into_sqlite.py`.

## Commands

```bash
python scripts/backup.py [dest-dir]          # local snapshot
python scripts/verify_backup.py <dir>        # quick_check DBs + re-hash evidence
python scripts/restore.py <dir> [target]     # restore into a SEPARATE dir
python scripts/restore.py <dir> --verify-only  # restore drill, writes nothing
python scripts/backup_offsite.py             # encrypt + upload to S3
```

`scripts/backup.sh [dest]` is a thin wrapper around `store.backup_all()`.

## Verification rules

- A backup is **not** successful until `verify_backup.py` exits 0: both
  databases pass `PRAGMA quick_check`, project/run trees are non-empty,
  every evidence-manifest SHA-256 re-verifies, and — when present — the
  reference DB passes quick_check with its inventory/manifest files.
- `scripts/backup.py` refuses to encrypt or keep a snapshot that fails
  verification.

## Off-site backups

`scripts/backup_offsite.py` runs the full pipeline: snapshot → verify →
tar → GPG AES256 (passphrase on stdin via `--passphrase-fd 0`, never in
argv) → S3 upload → **remote verification** → prune.

Remote verification checks, in order:

1. `head_object` — the remote object must exist.
2. `ContentLength` must equal the local archive size.
3. The object is streamed back and its SHA-256 computed; it must equal
   the local archive's SHA-256. A same-size corrupted object is rejected.

Only after all checks pass are the local temporary artefacts deleted —
on any failure the snapshot and encrypted archive remain in the scratch
directory for inspection/retry.

Environment: `FIELDPROOF_BACKUP_S3_BUCKET` (required),
`FIELDPROOF_BACKUP_S3_PREFIX` (default `fieldproof/`),
`FIELDPROOF_BACKUP_S3_ENDPOINT_URL` (optional S3-compatible endpoint),
`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_DEFAULT_REGION`,
`FIELDPROOF_BACKUP_PASSPHRASE` (required),
`FIELDPROOF_BACKUP_RETENTION` (days; 0 = keep all — prefer a bucket
lifecycle policy too), `FIELDPROOF_BACKUP_TMP_DIR`.
`pip install -r requirements-ops.txt` for boto3.

## Scheduled backups

When `FIELDPROOF_BACKUP_INTERVAL_SECONDS > 0` the API process runs
`scripts/backup_scheduler.py` in its lifespan:

- interval must be ≥ 3600 s when enabled (`render.yaml` currently sets
  `0` for the hackathon deploy; use `21600` = 6 h once S3 is configured);
- retry delay `FIELDPROOF_BACKUP_RETRY_SECONDS` (default 900);
- state persists in `FIELDPROOF_BACKUP_STATE_FILE` (default
  `/data/backup_state.json` in Docker);
- first start with no valid successful state runs a backup immediately;
- a backup is only recorded as successful **after** remote verification;
- failures retry without touching the last-success record;
- malformed state JSON or an unparseable `last_success_at` is quarantined
  to `<file>.corrupt-<UTC timestamp>` and treated as "no valid state" —
  never as success. State-file I/O errors propagate as failures.
- startup **fails** if the interval is set without the S3 bucket or
  passphrase, or below the 1 h minimum.

**Single instance only.** There is no distributed lock; do not run
multiple backend replicas with the scheduler enabled.

## Restore procedure

1. Retrieve and decrypt: `gpg -d fieldproof-backup-*.tar.gpg | tar -xf -`
   (passphrase = `FIELDPROOF_BACKUP_PASSPHRASE`).
2. Verify the snapshot: `python scripts/verify_backup.py <dir>`.
3. Restore into a **separate** directory/environment:
   `python scripts/restore.py <dir> /path/to/restore-target`
   (`--verify-only` for drills). The script refuses live output paths.
4. For the reference pack, point `FIELDPROOF_REFERENCE_DATA_DIR` at the
   restored `reference_data/` tree (or move it into place) and re-run
   `reference_data/validate_pack.py`.
5. Post-restore checks (ops/DEPLOY.md): project/user/run counts,
   evidence hashes, approval history, session revocation, report
   availability. Run a restore drill monthly.

## Cadence guidance

Database every 6 h (production default), evidence/projects daily,
before every migration and before major releases; monthly restore drill.
Backups on the same disk do not survive disk failure — the off-site
scheduler is the mitigation; keep `FIELDPROOF_BACKUP_S3_*` secrets set
and prove them with a drill.
