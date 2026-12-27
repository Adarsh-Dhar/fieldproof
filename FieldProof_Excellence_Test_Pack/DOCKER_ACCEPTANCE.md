# Docker / Nginx Acceptance Protocol

## Preconditions

- Docker Desktop running.
- Latest FieldProof source and hardening patch applied.
- `.env` configured with strong local secrets.
- `FIELDPROOF_ENV=production` for authenticated local hardening tests.
- `FIELDPROOF_ALLOW_SELF_REGISTRATION=0`.
- Only loopback host port bindings (`127.0.0.1:8080:80`, `127.0.0.1:18000:8000`).

## Automated check

From the FieldProof source root:

```bash
bash /path/to/FieldProof_Excellence_Test_Pack/scripts/docker_acceptance.sh
```

## Manual acceptance

| ID | Test | Excellent acceptance evidence |
|---|---|---|
| DKR-01 | `docker compose config` | Valid configuration; no unintended public binds |
| DKR-02 | Frontend and backend containers | Both healthy/running; restart policy appropriate for local app |
| DKR-03 | Nginx `/api` proxy | `/api/healthz` and `/api/readyz` return expected JSON through port 8080 |
| DKR-04 | Local bind | Frontend and backend bind only to loopback |
| DKR-05 | Tesseract | `tesseract --version` succeeds inside backend image |
| DKR-06 | Persistent data | Project and run survive container recreation without deleting volume |
| DKR-07 | Evidence persistence | Uploaded file hash is unchanged after restart |
| DKR-08 | Evidence list refresh | Files page refetches on mount/project switch and displays stored files |
| DKR-09 | Audit recovery | Awaiting-approval run recovers correctly after backend restart; no false `finished` status |
| DKR-10 | Execution observability | Previous run events remain readable after restart |
| DKR-11 | Evidence snapshot | Old-run ZIP contains original ingested files and matching hashes |
| DKR-12 | Backup integrity | SQLite `PRAGMA integrity_check` is `ok` for each backed-up database |
| DKR-13 | Restore drill | Restore into scratch location succeeds and key record counts match |
| DKR-14 | Offline/live labeling | Every run clearly reports its persisted execution mode |
| DKR-15 | Shutdown/restart | No data loss when using `docker compose down` then `up`; never use `down -v` for routine stop |

## Commands

```bash
docker compose config
docker compose up -d --build
docker compose ps
curl -i http://127.0.0.1:8080/api/healthz
curl -i http://127.0.0.1:8080/api/readyz
curl -sS http://127.0.0.1:8080/api/auth/config | python -m json.tool
docker compose exec backend tesseract --version
```

For restart recovery, first create a synthetic audit that pauses at the approval gate. Then:

```bash
docker compose restart backend
```

Refresh the run list and verify it remains recoverable at `awaiting_approval`, with the same API run ID, internal run ID and prior execution events. If it is incorrectly marked finished/interrupted or cannot be approved, record `DKR-09` as Fail and do not claim excellent Docker lifecycle reliability.
