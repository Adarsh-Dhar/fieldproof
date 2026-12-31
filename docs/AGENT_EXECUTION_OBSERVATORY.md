# Agent Execution Observatory

## Purpose

The Observatory exposes the actual execution history of a FieldProof audit. It
is a read-only view over append-only execution events stored in the existing
SQLite document store. It does not replace the audit report, findings, verdicts,
agent-error records or human approval records.

## Architecture

- `fieldproof/observability.py` creates privacy-conscious events and aggregates
  them into agent, tool and stage operations.
- `fieldproof/workflow.py` records workflow stages, agent attempts, retries,
  decisions and handoffs.
- `fieldproof/tools.py` wraps registered read-only ADK tools and records their
  operation, duration, success/failure, and parent agent operation when ADK
  exposes the active agent context.
- `fieldproof/cli.py` and `fieldproof/api.py` publish the internal run ID as
  soon as the workflow creates it, so the UI can observe a live run before
  human approval.
- `GET /runs/{run_id}/execution` returns a run-scoped read-only trace and
  aggregate summaries. It requires `audits.read`.
- `frontend/src/components/AgentExecutionTrace.tsx` renders the workflow,
  agents, tools, timeline, metrics and JSON export inside Audit Execution.

## Event types

Workflow and stage events include `workflow_started`, `workflow_failed`,
`workflow_completed`, `stage_started`, `stage_completed`, `stage_failed`,
`stage_skipped`, `stage_cancelled` and `handoff`.

Cancellation is cooperative: `POST /runs/{id}/cancel` sets a per-job
`threading.Event` that workflow nodes and agent calls check between units of
work. The run records `cancellation_requested` (who/when/reason), any in-flight
agent ends with `agent_cancelled`, the open stage closes with
`stage_cancelled`, and the run terminates with `workflow_cancelled` — never
`workflow_failed` or `workflow_completed`. Completed findings and events are
preserved and the job settles as `cancelled`.

Agent events include `agent_started`, `agent_attempt_started`,
`agent_attempt_succeeded`, `agent_attempt_failed`, `agent_retry`,
`agent_completed`, `agent_failed` and `agent_skipped`.

Tool events include `tool_started`, `tool_completed` and `tool_failed`.

Decision events include `claim_extraction_result`,
`deterministic_check_result`, `claim_assessed`, `review_decision`,
`remediation_plan_saved`, `guardrail_intervention`,
`human_approval_requested`, `human_approval_recorded`,
`human_finding_decision`, `human_evidence_requested`,
`human_evidence_request_fulfilled` and `human_remediation_progress`.

The `human_*` events are emitted by the Review Workbench API endpoints, so
individual reviewer actions — confirming/disputing/marking findings not
applicable, requesting and fulfilling evidence, and recording remediation
progress — appear in the same append-only execution history as the agents
that produced the findings.

`guardrail_intervention` records each deterministic rule that overrides a
model-proposed verdict, including the rule name, the proposed verdict and the
final verdict — so guardrail action is visible per claim rather than only in
the aggregate verdict.

Every workflow node is wrapped so an unexpected exception closes the open
stage with `stage_failed` and the run with `workflow_failed`; a `stage_started`
event can never be left dangling without a terminal event.

## Privacy model

The event stream stores SHA-256 digests, key names, collection counts, status
codes, safe identifiers, error categories and timings. It does not store raw
agent prompts, raw source quotations, uploaded document text, observation
records or precise coordinates. Full source material remains in the existing
run evidence snapshot and is subject to the existing evidence permissions.

Digests are integrity references, not proof that an assessment is scientifically
correct. The Observatory is an engineering trace, not an ecological accuracy
score.

## Local use

1. Start the local stack with `docker compose up -d --build`.
2. Sign in using an account with permission to read audits.
3. Open a project's Audit Execution page and select a run.
4. Expand **Execution Observatory**.
5. Use the All / Failures / Retries / Incomplete filter chips to isolate
   problem events across the Workflow, Agents, Tools and Event timeline tabs.
6. Export the safe execution trace as JSON when needed.

The JSON export contains hashes and summaries, not full source contents.

## Limits

- Execution events are capped at 5,000 in the API response. A `truncated` flag
  indicates whether the displayed timeline omits later events; aggregate counts
  are computed from the complete stored event set.
- Tool-to-agent parent correlation uses ADK's active agent metadata where the
  installed ADK version exposes it. Tool events still retain invocation and
  function-call identifiers when available.
- This observability stream does not claim to be a distributed tracing system.
  It is scoped to one local FieldProof audit run and its ADK execution.


## Reliability status

The execution endpoint now includes a `reliability` summary with provider
circuit state, retry/failure counts, failure categories and the derived run
quality (`complete` or `partial`). A provider circuit opens immediately for
terminal quota/billing/auth failures or after the configured number of
consecutive transient failures. See [`RELIABILITY_LAB.md`](RELIABILITY_LAB.md).
