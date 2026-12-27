# Pack manifest

- `FieldProof_Excellence_Acceptance_Guide.pdf` - 11-page acceptance guide.
- `README.md` - complete usage instructions and reference expectations.
- `DOCKER_ACCEPTANCE.md` - Docker/Nginx/persistence/restart/backup protocol.
- `SECURITY_ACCEPTANCE.md` - role matrix and security test catalogue.
- `LIVE_GEMINI_VALIDATION.md` - synthetic live provider test protocol.
- `KNOWN_GAPS_AND_SCOPE.md` - limitations and known defect register.
- `FIELD_TEST_RECORD.md` - ecologist/operator session record.
- `EXCELLENCE_SCORECARD.csv` - all dimensions target Excellent; actual result starts Not run/Not assessed.
- `DEFECT_LOG.csv` - known findings, severity and retest evidence.
- `LOCAL_RUNBOOK.md` - command quick reference.
- `forms/ECOLOGIST_SIGNOFF_FORM.md` and `.pdf` - independent professional review form.
- `scripts/verify_test_inputs.py` - synthetic fixture verifier.
- `scripts/privacy_fixture_check.py` - run against FieldProof's coordinate scanner.
- `scripts/docker_acceptance.sh` - local Docker acceptance checks.
- `scripts/security_probe.py` - non-destructive role/permission probe.
- `scripts/live_gemini_acceptance.sh` - serial live synthetic evaluation.
- `scripts/generate_oversize_fixture.py` - sparse oversize upload test input generator.
- `scripts/generate_documents.py` - source for the two included PDFs.
- `test-inputs/good/` and `test-inputs/flawed/` - seven-file Oakridge Meadow controls.
- `test-inputs/edge-cases/` - malformed and claim-semantics fixtures.
- `test-inputs/security/` - safe attack strings and negative-upload fixtures.
- `test-inputs/privacy/` - synthetic coordinate-bearing examples for privacy scanner tests.
- `patches/fieldproof-excellence-hardening.patch` - local code hardening patch for `fieldproof-main(10).zip`.

No local account passwords, API keys, production secrets or real ecological records are included.
