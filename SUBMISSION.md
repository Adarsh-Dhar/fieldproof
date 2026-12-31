# FieldProof — Hackathon Submission Pack

**AI-powered Ecological Evidence Auditing**

Eight specialised agents. Deterministic ecological checks. Adversarial claim
review. Human oversight. Fully traceable evidence.

> Every important ecological conclusion can be traced back to its original
> evidence and reviewed by a human.

---

## 1. What FieldProof is

FieldProof audits whether an ecological survey report's claims are supported
by the evidence submitted with it. A consultant submits a report plus its
underlying records (PDF report, CSV observation/survey/weather files,
GeoJSON boundary/routes/habitats). FieldProof:

1. Snapshots and hashes the evidence — an immutable manifest binds the audit
   to exactly what was submitted.
2. Runs **deterministic ecological checks** (coverage, timing, methodology,
   integrity) from a versioned rulebook.
3. Runs **eight specialist agents** that extract claims, explain findings,
   audit each claim against evidence, adversarially challenge verdicts and
   plan remediation — all through **read-only evidence tools**.
4. Applies **deterministic guardrails** that constrain unsupported AI
   conclusions and validate structured citations.
5. Pauses for **human review** — an authenticated reviewer records findings,
   dispositions, evidence requests and the final decision.
6. Supports **evidence-driven re-audit** — corrected evidence produces a new
   manifest, a new run and a finding-level comparison.
7. Issues a **professional report** (PDF/Markdown) plus an evidence appendix
   with a hash manifest.

FieldProof is an **evidence-audit tool, not ecological certification**. It
checks completeness, internal consistency and consistency with the Bat
Conservation Trust *Bat Surveys for Professional Ecologists* (4th ed.,
amended 25 March 2024). Current rulebook scope: **night-time bat walkover
(NBW) surveys in England**. The rulebook is marked
`verification_status: pending_ecologist_review` until a qualified ecologist
signs it off.

## 2. The seven product messages

- **Specialist multi-agent architecture** — eight agents, separated
  responsibilities, explicit "cannot do" boundaries.
- **Adversarial claim deliberation** — claims can be challenged,
  reconsidered and revised; every revision is preserved.
- **Deterministic scientific guardrails** — code-based checks constrain
  unsupported AI conclusions.
- **Geospatial evidence intelligence** — observations, coverage and habitats
  are inspectable on a map bound to the audit snapshot.
- **Immutable evidence provenance** — sources, hashes, claims and findings
  remain linked end to end.
- **Human-controlled decisions** — AI assessments never replace authorised
  professional approval.
- **Evidence-driven re-audit** — corrections are assessed against new
  evidence and closing tests, not human say-so.

## 3. Running it locally

```bash
cp .env.example .env        # add GOOGLE_API_KEY for live Gemini inference
docker compose up -d --build
./scripts/prepare_demo.sh   # idempotent golden-path synthetic demo
```

Open **http://localhost:8080**. Without `GOOGLE_API_KEY` the app runs in
clearly labelled **offline scripted mode** — it demonstrates the full
workflow plumbing but is not live model judgement.

Scripts: `scripts/start_local.sh`, `scripts/stop_local.sh` (keeps data),
`scripts/prepare_demo.sh`, `scripts/reset_demo.sh` (removes only synthetic
`demo_*` projects — real projects are never touched).

## 4. Demo projects

| Project | Purpose |
|---|---|
| Clean survey (`clean`) | Well-documented control — normal ingestion and audit |
| Flawed survey (`flawed`) | Missing equipment, incomplete weather, invalid references, route gaps, unsupported claims |
| Corrected survey (`corrected`) / correction pack | Remediation and re-audit comparison |

All demo data is synthetic and isolated in `demo_*` project folders.

## 5. Seven-minute judge walkthrough

See `docs/JUDGE_WALKTHROUGH.md` for the full timed script. In short:

1. Projects → open the flawed synthetic submission
2. Inspect evidence readiness (Ready / warnings / blockers + manifest hash)
3. Run the audit — watch the Execution Observatory record real agent
   attempts, tool calls, retries and handoffs
4. Open a contradicted or unsupported claim → claim deliberation history
   (proposal → guardrails → adversarial challenge → revision)
5. Follow the evidence to its source record and locate it on the map
6. Record a human finding review in the workbench
7. Apply the corrected evidence pack → re-check readiness → re-audit →
   compare → approve → export the PDF report and evidence ZIP

Recorded (offline-scripted) results and fresh live audits are always
distinguishable in the UI — offline runs are labelled "scripted", never
"live AI".

## 6. Model and API disclosure

- **Model:** Google Gemini (`gemini-3.1-flash-lite` by default;
  `FIELDPROOF_MODEL` configurable) via the `google-adk` framework.
- **API key:** `GOOGLE_API_KEY` — required only for live inference.
- **Offline mode:** deterministic scripted model responses exercise the
  identical pipeline, clearly labelled as non-AI.
- **Reliability:** per-run provider circuit breaker, bounded retries with
  pacing for quota-limited tiers, and degraded-run marking — see
  `docs/RELIABILITY_LAB.md`.
- No evidence content, prompts or coordinates are written to telemetry;
  the observability layer records identifiers, hashes, statuses and
  durations only.

## 7. Evaluation results

See `docs/EVALUATION.md` and the latest report under
`acceptance-results/`. The benchmark measures **software invariants** on
synthetic fixtures (claim extraction, citation validity, guardrail
behaviour, seeded-defect detection, prompt-injection resistance) — it does
**not** measure ecological accuracy.

## 8. Known limitations (disclosed honestly)

- **`CLEAN-001` false positive:** a live `clean`-scenario run on
  2026-12-27 produced one unexpected finding (7/8 applicable invariants
  passed; the run was not degraded). The finding ID and cause must be read
  from the corresponding evaluation artifact before explanation; it is an
  open quality item, not a waived invariant.
- **Rulebook pending professional review** — `pending_ecologist_review`
  until a qualified ecologist signs off.
- **Scope limited** to England NBW surveys; other survey types and
  jurisdictions are out of scope.
- **Live model results vary** with provider availability and quota;
  offline mode demonstrates plumbing only.
- **Synthetic evaluation ≠ ecological accuracy** — invariants measure
  software behaviour on fixtures.
- Human approval is required; findings are **not** compliance certification.

## 9. Submission assets

- **Repository:** *(add public repo URL)*
- **Recorded demo:** *(add recording link)*
- **Architecture diagram:** `docs/ARCHITECTURE.md`,
  `docs/AGENT_ORCHESTRATION.md`
- **Agent responsibilities & boundaries:** `docs/AGENT_ORCHESTRATION.md`
  and the in-app `/architecture` page
- **Demo walkthrough script:** `docs/JUDGE_WALKTHROUGH.md`
- **Screenshots for Devpost:** Overview command centre, Agent Observatory
  (Execution Observatory on a completed run), Evidence Map, Claim
  Deliberation history, final Report — capture from a recorded run so all
  evidence is genuine persisted output.
