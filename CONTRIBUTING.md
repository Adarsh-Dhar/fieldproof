# Contributing to FieldProof

Thanks for your interest. FieldProof is a pre-1.0 beta; contributions
that improve audit correctness, evidence integrity, security or test
coverage are especially welcome.

## Ground rules

1. **Never weaken a test to make it pass.** If a test fails, find the
   root cause. Security and integrity checks fail closed by design —
   do not "fix" them by loosening assertions.
2. **No fabricated data.** Do not invent credentials, licences,
   professional sign-offs, ecological findings or test evidence.
3. **No real client data in Git.** Survey evidence, personal data and
   private databases must never be committed. Demo fixtures under
   `demo/projects/` are synthetic by construction — keep them that way.
4. **Preserve audit semantics.** Claim verdicts must remain traceable to
   citable evidence; AI findings stay visibly separate from deterministic
   findings; nothing auto-approves an audit.
5. Keep changes focused and incremental; match the surrounding code
   style (compact, stdlib-first Python; TypeScript React frontend).

## Development setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m demo.make_demo
python -m pytest -q

cd frontend && npm ci && npm test -- --run && npm run build
```

Full quickstart: `docs/QUICKSTART.md`. Deployment: `ops/DEPLOY.md`.

## Before submitting

Run the same checks CI runs:

```bash
python -m compileall -q fieldproof scripts evaluation tests
python -m pytest tests -q
cd frontend && npm ci && npm test -- --run && npm run build
docker compose config -q
gitleaks git . --config .gitleaks.toml   # if installed
```

- Backend tests live in `tests/` (unit + API). Reference-data adapter
  tests are under `tests/reference_data/`; survey-module tests under
  `tests/surveys/`.
- Frontend tests are Vitest + Testing Library under `frontend/src`.
- Add tests for every security- or reliability-relevant change.
- Update docs (`README.md`, `docs/`, `ops/`) and `CHANGELOG.md` when
  user-visible behaviour changes.
- Do not commit `.env`, `runs/`, `local-backups/`, generated
  `reference_data/raw|normalized|*.sqlite` artefacts, or demo project
  copies — `.gitignore` covers these; keep it that way.

## Reporting bugs and security issues

See `SECURITY.md`. Ordinary bugs: open an issue with reproduction steps,
the commit hash and relevant logs (redact secrets and personal data).

## License

By contributing you agree your contributions are licensed under the same
terms as the repository. If the project has no `LICENSE` file yet, ask a
maintainer before assuming terms — do not add one on your own.
