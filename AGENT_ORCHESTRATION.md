# Agent orchestration and decision boundaries

## The eight specialist agents

The agent names and tools below reflect `fieldproof/agents.py`.

| Agent | Role | Typical tools | What it cannot do |
|---|---|---|---|
| `intake` | Extract checkable report claims, exact quotations, page/source locators and disclosed limitations | Project text/evidence retrieval | Invent or paraphrase quotations; approve a run |
| `coverage` | Explain spatial, route and habitat findings and affected claims | `search_project_text`, `get_rule` | Change or dismiss deterministic findings |
| `timing` | Explain survey timing, weather and effort findings | `list_survey_visits`, `get_rule` | Turn review indicators into unsupported automatic failures |
| `methodology` | Explain documentation gaps and disclosed deviations | `list_survey_visits`, `search_project_text`, `get_rule` | Infer competence from a missing qualification name alone |
| `integrity` | Explain record integrity and taxonomy consistency issues | `get_evidence`, `match_taxon` | Identify a species from a photograph or treat missing records as absence |
| `claim_auditor` | Assess one extracted claim against original evidence and findings | Read-only evidence tools and public context lookup | Cite unseen evidence, use finding IDs as original evidence, approve a run |
| `reviewer` | Independently challenge or accept a claim assessment | Read-only evidence tools | Write audit records or approve a run |
| `remediation` | Propose an action and a test for every finding | `get_findings`, `get_rule` | Certify that remediation was performed or a finding resolved |

## Implemented workflow sequence

```mermaid
flowchart TD
  A[Ingest evidence snapshot] --> B[Intake agent]
  B --> C[Coverage check]
  B --> D[Timing check]
  B --> E[Methodology check]
  B --> F[Integrity check]
  C --> G[Join]
  D --> G
  E --> G
  F --> G
  G --> H[Claim auditor]
  H --> I[Deterministic citation and verdict guard]
  I --> J[Adversarial reviewer]
  J -->|Challenge within bounded rounds| H
  J -->|Accepted or bounded loop ends| K[Remediation planner]
  K --> L[Human approval pause]
```

Each check branch is deterministic first. Its specialist agent explains the
result; the agent does not replace the check. The actual graph is in
`fieldproof/workflow.py`; `MAX_REVIEW_ROUNDS` is configured in
`fieldproof/config.py`.

## Decision provenance

A claim's current verdict is only the latest projection. The deliberation log
preserves each assessment revision, the model proposal, the post-guard verdict,
guardrail reason codes, adversarial outcomes and their timestamps. A human
review event remains separate from that AI history.

A model's text that mentions an evidence ID is not automatically a structured
citation. Structured `evidence_for` and `evidence_against` lists are validated
against run records. Unknown IDs are rejected or marked unresolved according
to the relevant workflow stage.

## Execution observability

The Execution Observatory reads append-only events for agent starts,
attempts, retries, completions and failures; deterministic stages; tool
calls; handoffs; claim decisions; guardrail interventions; and human actions.
The observability layer is a record of execution, not an independent source
of ecological truth.

Payload privacy is intentional: telemetry uses identifiers, hashes, safe
summaries, statuses and duration values. It should not duplicate raw source
documents, full prompts or precise ecological coordinates.

## Retry and safe-degradation policy

`fieldproof/reliability.py` classifies provider failures. Transient rate limits,
selected 5xx errors and timeouts may be retried with bounded delay. Terminal
quota, billing or authentication failures open the per-run circuit. Malformed
structured output is an agent-output failure, not evidence that the provider
itself is unhealthy. Deterministic checks continue where possible. Runs with
critical incomplete stages are marked partial/degraded and cannot be treated
as a completed, approved audit.

## Where to inspect

- Agent prompts and tool registration: `fieldproof/agents.py`
- Workflow nodes and edges: `fieldproof/workflow.py`
- Read-only tools: `fieldproof/tools.py`
- Deterministic checks and rule identifiers: `fieldproof/checks.py`,
  `fieldproof/rules.yaml`
- Execution telemetry: `fieldproof/observability.py`
- Reliability policy: `fieldproof/reliability.py`
- Claim revision history: `fieldproof/deliberation.py`
- Evaluation invariants: `evaluation/invariants.yaml`
