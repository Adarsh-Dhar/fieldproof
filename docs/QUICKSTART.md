# FieldProof quickstart

The shortest path to a running system. Full details live in `README.md`
and `ops/DEPLOY.md`.

## Docker (recommended)

```bash
cp .env.example .env        # live audits use a Gemini key added in Settings (BYOK)
docker compose up -d --build
```

Open http://localhost:8080. Provision the synthetic demo with
`./scripts/prepare_demo.sh`. Health checks: `/api/healthz`, `/api/readyz`
on the backend (port 18000 locally).

## Local development (no Docker)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m demo.make_demo
python -m fieldproof.cli flawed --offline   # scripted audit, no credentials
python -m pytest -q
```

Frontend:

```bash
cd frontend && npm ci && npm run dev        # proxies to the API
npm test -- --run && npm run build
```

## First administrator account

Password auth requires at least one administrator. Create one directly
against the store (no API needed):

```bash
.venv/bin/python scripts/manage_user.py create \
    --name "Your Name" --email you@example.com --role administrator
```

You are prompted for the password (never echoed, never stored in the
repo). See `scripts/manage_user.py --help` for `list`/`set-password`.

## Optional: biodiversity reference data

```bash
python reference_data/bootstrap_reference_data.py \
    --data-dir reference_data --nbn-lat <lat> --nbn-lon <lon> \
    --nbn-max-records 3000 --accept-nbn-terms
python reference_data/validate_pack.py
```

Then set `FIELDPROOF_REQUIRE_REFERENCE_DATA=1` to make `/readyz` fail
when the pack is missing or corrupt. Details: `docs/DATA_SOURCES.md`,
`reference_data/README.md`.

## Optional: scheduled off-site backups

Set `FIELDPROOF_BACKUP_INTERVAL_SECONDS` (≥3600 when enabled; `render.yaml`
currently uses `0` for the hackathon deploy), `FIELDPROOF_BACKUP_S3_BUCKET`,
`FIELDPROOF_BACKUP_PASSPHRASE` and AWS credentials. Requires
`pip install -r requirements-ops.txt`.
Details: `docs/BACKUP.md`, `ops/DEPLOY.md`.
