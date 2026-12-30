# Audit methodology

What FieldProof actually does when it audits a survey, and what it
deliberately does not do.

## Product boundary

FieldProof is an **evidence audit** for England night-time bat walkover
(NBW) surveys against the Bat Conservation Trust *Bat Surveys for
Professional Ecologists* (4th edition, amended 25 March 2024). It is not
a regulatory certification, not species identification, and not a
replacement for a licensed ecologist. Every report states this boundary.

## Pipeline

1. **Ingest** — survey reports and evidence files are uploaded per
   project; files are hashed (SHA-256) into an evidence manifest.
   Unreadable or unverifiable uploads are rejected, not silently stored.
2. **Extraction** — specialist agents extract factual claims from the
   documents (weather, effort, species detections, absence claims,
   methodology statements). Claims carry proposed evidence citations.
3. **Deterministic checks** — `fieldproof/rules.yaml` +
   `fieldproof/checks.py` verify claims against stored evidence and the
   rulebook: weather plausibility, effort consistency, internal date/time
   coherence, unsupported superlatives, etc. These are reproducible and
   model-independent.
4. **Audit** — an auditor agent weighs each claim against the evidence
   and assigns supported / partially-supported / unsupported verdicts.
   Verdicts may only cite evidence IDs that resolve through
   `store.lookup()`; fabricated citations are rejected.
5. **Adversarial review** — a reviewer challenges verdicts; challenges
   are resolved or escalated, never auto-dismissed.
6. **Remediation** — a planner assigns closing actions for findings.
7. **Human gate** — nothing is approved automatically. A reviewer with
   the approval permission records approve/reject with reviewer identity
   and evidence-review acknowledgement. `reject` is always available;
   `approve` can additionally require a verified rulebook snapshot
   (`FIELDPROOF_REQUIRE_VERIFIED_RULEBOOK_FOR_APPROVAL=1`).

## Finding classes

- **Deterministic findings** come only from the rulebook checks.
- **AI findings** (model-judgement issues) are stored and displayed
  separately; they are never merged into or counted as deterministic
  results. Evaluation invariant CLEAN-001 verifies the clean fixture has
  zero deterministic findings while still reporting AI findings
  separately.
- Degraded execution (provider errors, retries exhausted, partial
  extraction) is recorded via reliability metrics and `degraded` flags —
  a degraded run is never labelled a clean success.

## Rulebook versioning and sign-off

- `fieldproof/rules.yaml` is the deployed rulebook. Every audit snapshots
  the rulebook **and** its verification state at run creation
  (`meta.rulebook_snapshot`); reports render from the snapshot, so later
  rulebook edits cannot rewrite history. Runs without a snapshot report
  `not_snapshotted`.
- Professional verification is a human workflow: a qualified ecologist
  reviews the YAML, an administrator records the sign-off via
  `POST /rulebooks/{module}/verification` (the server computes the
  rulebook SHA-256 and stamps `recorded_by` from the session; the shared
  API key cannot sign off). `GET /methodology` reports live status.
- FieldProof never sets `verification_status: verified` itself.

## Reproducibility and evaluation

- Offline mode (`--offline`, evaluation harness) uses the scripted
  `OfflineModel`: deterministic, credential-free, explicitly labelled
  offline — it validates plumbing, invariants and citation integrity,
  not model quality.
- Live mode calls the configured Gemini provider; results depend on
  model version, quota and availability. The evaluation harness
  (`evaluation/harness.py`, `docs/EVALUATION.md`) records run IDs,
  model/provider, build SHA, per-invariant results, findings, evidence
  citations and errors for every run.
- Evaluation fixtures are synthetic (`demo/projects/`,
  `FieldProof_Excellence_Test_Pack/`); expected-rule ground truth is
  only scored where fixtures declare it.

## What the audit guarantees

- Every verdict is traceable to stored, hashed evidence or marked
  unsupported.
- Deterministic findings are reproducible from the rulebook snapshot.
- Human approval is always required; automation never approves.
- Audit history is immutable per run — re-audits create new runs and
  diffs compare against the last **approved** run only.
