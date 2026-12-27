# Local Test Runbook - quick command reference

Run from the relevant location. This does not deploy or expose FieldProof publicly.

## A. Validate pack inputs

```bash
python3 scripts/verify_test_inputs.py
```

## B. Apply code hardening (from FieldProof source root)

```bash
git apply --check /path/to/patches/fieldproof-excellence-hardening.patch
git apply /path/to/patches/fieldproof-excellence-hardening.patch
```

## C. Rebuild local containers

```bash
docker compose up -d --build
bash /path/to/scripts/docker_acceptance.sh
```

## D. Test security

```bash
python3 /path/to/scripts/security_probe.py --base-url http://127.0.0.1:8080/api
```

Run login throttling last and only with confirmation; it temporarily limits the caller IP:

```bash
python3 /path/to/scripts/security_probe.py --base-url http://127.0.0.1:8080/api --check-login-throttle --confirm-rate-limit
```

## E. Test data upload

Create two distinct synthetic projects. Upload exactly seven files to each from `test-inputs/good/` and `test-inputs/flawed/`. Refer to README for exact metadata.

## F. Offline evaluation

```bash
docker compose exec backend python evaluate.py --scenarios all --iterations 1
```

## G. Live Gemini test (synthetic data only)

```bash
bash /path/to/scripts/live_gemini_acceptance.sh
```

## H. Generate an oversize test file

```bash
python3 /path/to/scripts/generate_oversize_fixture.py --max-mb 50 --output /tmp/fieldproof-oversize.bin
```

Use only in disposable local project and delete after the test.

## I. Backup

Use the existing application backup script/runbook. Verify every SQLite backup with `PRAGMA integrity_check` and restore only into a scratch location.

## J. Record results

Update `EXCELLENCE_SCORECARD.csv` and `DEFECT_LOG.csv` with actual evidence. Leave ratings Not run / Not assessed until verified.
