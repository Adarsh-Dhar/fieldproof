# FieldProof architecture

## Product boundary

FieldProof audits whether the claims in an England night-time bat walkover
(NBW) survey report are supported by the submitted evidence. It is an
**evidence-audit and review workflow**, not ecological certification, a
species-identification system, or a replacement for a qualified ecologist.
The current rulebook scope is the Bat Conservation Trust *Bat Surveys for
Professional Ecologists*, fourth edition, amended 25 March 2024. Its
verification status remains pending until a qualified ecologist has actually
reviewed it.

## Runtime architecture

```mermaid
flowchart TB
  subgraph UI[React 18 / Vite application]
    SPA[Project workspace]
    MAP[Evidence map and traceability]
    OBS[Execution Observatory]
    DELIB[Claim deliberation]
    REVIEW[Human review and approval]
    REPORT[PDF, Markdown and evidence ZIP]
  end
  subgraph API[FastAPI service]
    AUTH[Authentication and RBAC]
    ROUTES[Project, run, review and export APIs]
    INGEST[Ingestion and immutable run snapshot]
    WF[Google ADK workflow]
    STORE[SQLite document store]
  end
  subgraph AI[Agent and check layer]
    INTAKE[Intake agent]
    CHECKS[Four deterministic check branches]
    EXPLAIN[Coverage, timing, methodology and integrity agents]
    CLAIM[Claim auditor]
    ADV[Adversarial reviewer]
    REM[Remediation planner]
    TOOLS[Read-only evidence tools]
  end
  SPA --> ROUTES
  MAP --> ROUTES
  OBS --> ROUTES
  DELIB --> ROUTES
  REVIEW --> ROUTES
  REPORT --> ROUTES
  ROUTES --> AUTH
  ROUTES --> INGEST
  ROUTES --> STORE
  INGEST --> STORE
  INGEST --> WF
  WF --> INTAKE
  INTAKE --> CHECKS
  CHECKS --> EXPLAIN
  EXPLAIN --> TOOLS
  CLAIM --> TOOLS
  ADV --> TOOLS
  CLAIM <--> ADV
  WF --> REM
  INTAKE --> STORE
  CHECKS --> STORE
  EXPLAIN --> STORE
  CLAIM --> STORE
  ADV --> STORE
  REM --> STORE
  ROUTES --> WF
  STORE --> ROUTES
```

The Mermaid diagram is a logical view. The implemented ADK workflow edges and
node definitions in `fieldproof/workflow.py` are authoritative.

## Main runtime components

| Component | Responsibility | Source |
|---|---|---|
| React application | Project workspace, map, claim review, approvals and reports | `frontend/src/` |
| FastAPI | Authenticated API, validation, orchestration entry points and exports | `fieldproof/api.py` |
| Ingestion | Parse source files and preserve run-specific evidence snapshot | `fieldproof/ingest.py` |
| ADK workflow | Coordinate specialist agents, check branches, review loop and approval pause | `fieldproof/workflow.py` |
| Agent definitions | Eight prompt-specialised agents and output schemas | `fieldproof/agents.py` |
| Read-only tools | Query observations, surveys, evidence, findings and rules | `fieldproof/tools.py` |
| Deterministic checks | Coverage, timing, methodology and integrity rules | `fieldproof/checks.py` |
| Persistence | SQLite document records and ADK session database | `fieldproof/store.py`, `fieldproof/config.py` |
| Reliability policy | Provider error classification, retries, circuit breaking and run quality | `fieldproof/reliability.py` |
| Execution telemetry | Append-only agent, tool, stage, decision and handoff events | `fieldproof/observability.py` |
| Claim history | Append-only assessment revisions, guardrail events and lineage | `fieldproof/deliberation.py` |
| Evaluation | Isolated synthetic fixtures and software-behaviour invariants | `evaluation/`, `evaluate.py` |

## Audit lifecycle

1. A project manager provisions or selects a project and uploads the report
   and evidence files.
2. Readiness inspects technical prerequisites and calculates the evidence
   manifest. Warning acknowledgement is tied to that manifest digest.
3. The audit worker ingests the evidence and creates a run-specific snapshot.
4. The intake agent extracts checkable claims with source locations.
5. Coverage, timing, methodology and integrity checks execute as parallel
   deterministic branches. The corresponding specialist agents explain
   findings when relevant.
6. The claim auditor assesses extracted claims using source evidence and
   deterministic findings. Code validates citations and applies guardrails.
7. The adversarial reviewer can challenge an assessment. The bounded review
   loop is configured by `MAX_REVIEW_ROUNDS` in `fieldproof/config.py`.
8. The remediation planner proposes actions and closing tests.
9. The run pauses for an authorised human decision. It is not approved by an
   agent or by the evaluation harness.
10. A re-audit compares against a reviewer-decided baseline. A finding is
    resolved only when the applicable closing test passes.
11. Reports and the evidence appendix are generated from the run's immutable
    snapshot and stored audit records.

## State and provenance

The main document store is SQLite. Audit records are partitioned by run and
kind (claims, verdicts, findings, actions, reviews, evidence requests,
execution events and related records). The ADK session store is separate.
The Docker Compose stack uses the `fieldproof-data` volume at `/data` for
projects, run output and both databases.

Source evidence is snapshotted when ingested. SHA-256 digests and the stored
manifest make the source set used by an audit reproducible. The Evidence Map,
Traceability Explorer, PDF dossier and evidence ZIP refer to that run-specific
snapshot rather than whichever files happen to be in the project folder now.

## Trust boundaries and permissions

- Uploaded documents are untrusted data, never agent instructions.
- Agent tools are read-only; application code writes audit records.
- Citation identifiers must resolve to records in the run's evidence store.
- Finding identifiers are audit outputs, not original evidence citations.
- Precise coordinates require the dedicated permission; unauthorised views
  receive coarsened or redacted locations.
- Human finding dispositions, evidence requests, remediation progress and
  audit approvals are separate records with separate permissions.
- An AI response cannot approve an audit or mark a finding resolved.
- The service API identity cannot perform credential-gated ecological
  reviews or approvals.

## Local execution

The recommended local application is Docker Compose:

```bash
cp .env.example .env
# Add a server-side GOOGLE_API_KEY only when testing live Gemini mode.
docker compose up -d --build
```

Open `http://localhost:8080`. The backend API is reached through the frontend
Nginx proxy at `/api`; the backend port is not published by default. Exactly
one Uvicorn worker is used because audit jobs are in-process threads.

For hot-reload development, start FastAPI on port 8000 and Vite on port 5173.
See `README.md` and `MANUAL_STEPS.md` for the full local setup.

## Operational and scientific limitations

- Live Gemini mode sends the material required for model reasoning to Google.
  Use synthetic or public data unless the data owner has approved that
  processing.
- Offline mode uses `OfflineModel` scripted outputs. It tests plumbing and
  software behaviour; it is not an AI judgement.
- Synthetic evaluation invariants are not ecological-accuracy metrics.
- The rulebook is currently scoped to England NBW surveys and must be reviewed
  by a qualified ecologist before professional reliance.
- Model results can vary with model version, prompts, provider availability
  and input. The application preserves failures and review requirements
  instead of claiming perfect completion.
