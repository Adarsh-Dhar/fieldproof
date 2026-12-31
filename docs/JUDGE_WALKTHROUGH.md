# FieldProof judge walkthrough — 7 to 8 minutes

## Before recording

1. Start the local Docker Compose stack and open `http://localhost:8080`.
2. Sign in using separate local roles. Use the project manager to initiate
   the audit and an appropriately verified reviewer account for review and
   approval. Do not represent a test credential as a real qualification.
3. Check local runtime health with `curl http://127.0.0.1:18000/readyz`
   and confirm the build identifier.
4. Provision or select an isolated `demo_*` synthetic project (for example
   via `./scripts/prepare_demo.sh`) and open it from the Projects page.
   Never use personal or client evidence in a public recording.
5. Confirm whether the audit is **Live Gemini** or **Offline scripted**.
   The UI must keep that label visible.
6. For live mode, confirm the API key, quota and pacing before recording.
7. Use one audit run that has real persisted execution events and completed
   evidence references. Do not rely on hard-coded sample metrics.

## Run of show

| Time | Scene | What to demonstrate |
|---|---|---|
| 0:00–0:40 | Problem and scope | Why evidence-backed report auditing matters; explain England NBW scope and the non-certification boundary |
| 0:40–1:20 | Readiness | Inspect the manifest, missing/invalid inputs and actionable warnings |
| 1:20–2:30 | Agent execution | Show the four deterministic branches, eight agents, tool calls, retries, handoffs and any failures in the actual Observatory |
| 2:30–3:25 | Claim deliberation | Expand one claim and show proposed verdict, guardrail event, adversarial review, revision history and citations |
| 3:25–4:05 | Evidence Map | Select a recorded observation and a coverage review object; open their source references |
| 4:05–4:45 | Traceability | Follow claim/finding to original file, page or CSV row and SHA-256 |
| 4:45–5:30 | Human review | Show reviewer identity, finding disposition, evidence request and separate approval record |
| 5:30–6:25 | Re-audit | Apply the synthetic correction pack, rerun readiness, re-audit and inspect finding-level comparison |
| 6:25–7:10 | Deliverable | Download PDF and immutable evidence ZIP; show the manifest |
| 7:10–7:45 | Limits | State rulebook scope, synthetic evaluation limitations, model variability and need for professional review |

## Suggested narration

FieldProof checks whether an ecological survey report's conclusions are
supported by the submitted evidence. It does not certify ecological
compliance or determine species presence or absence from missing records.

The workflow begins with technical readiness. It then preserves the submitted
evidence in a run-specific snapshot. The intake agent extracts exact claims
and source locations. Four deterministic branches evaluate coverage, timing,
methodology and record integrity. Specialist agents explain relevant results.

The claim auditor assesses each claim against the source records. Deterministic
guardrails constrain unsafe or unsupported outputs. An adversarial reviewer can
challenge a claim, creating a visible revision history. The Execution
Observatory records actual attempts, tool calls, retries, decisions and
failures.

An authorised human reviewer makes the finding-level decisions. The re-audit
compares the new evidence manifest against a reviewer-decided baseline. Only
passing closing tests resolve findings. The final PDF and evidence appendix
preserve the audit record and the source files used for that run.

## Known evaluation finding to handle honestly

The live evaluation summary reported one `CLEAN-001` failure: a clean fixture
produced one unexpected finding, despite the run completing without agent or
tool failures. This is a model/output quality finding, not a harness defect.

Before recording, inspect the latest JSON evaluation report to identify the
exact finding ID, node, rule (if any), severity and evidence references. Do not
claim the clean positive control has zero false positives unless a later
re-run demonstrates that and the underlying issue has been reviewed. If it is
still unresolved, either show it as an honest limitation or use a separate
scenario for the main happy-path narrative and disclose the outstanding
benchmark result.

## Recording rules

- Use actual backend events and audit IDs. Never overlay simulated counts on a
  live run.
- If using the Reliability Lab simulator, label it as controlled fault
  injection, not a spontaneous provider outage.
- If using offline mode, state that it validates pipeline plumbing and
  software invariants, not live model judgement.
- Do not show passwords, API keys, tokens, unredacted precise coordinates or
  client data.
- Keep failed evaluation runs in the benchmark history; do not omit them to
  improve pass rates.
- Export the JSON and Markdown evaluation reports used for any metrics shown.

## Recording checklist

- [ ] Local environment and build identifier visible.
- [ ] Synthetic project badge visible.
- [ ] Live/offline mode labelled correctly.
- [ ] Actual Execution Observatory run open.
- [ ] One claim's deliberation history demonstrated.
- [ ] One map object and one source lineage demonstrated.
- [ ] Human review kept distinct from AI assessment.
- [ ] Re-audit comparison shown against an approved baseline.
- [ ] PDF and evidence ZIP exported.
- [ ] Known limitations and `CLEAN-001` addressed honestly.
