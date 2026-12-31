# Workstream 5 — UI polish, technical documentation and judge walkthrough

> **Historical note:** the Presenter Mode page (`/presentation`), the Guided
> Demo page (`/demo`) and their sidebar navigation have since been removed.
> The application now exposes only the real product workspace (Overview,
> Projects, My Work, Reports, Biodiversity, Settings, Agent Architecture).
> The sections below describe the original workstream as implemented; the
> presenter/demo UI they reference no longer exists. The backend demo fixture
> endpoints (`/demo/preflight`, `/demo/projects/{id}/reset`) are retained as
> internal QA tooling and are not reachable from the UI.

## Scope

This workstream improves the local-first presentation path. It does not add
new AI agents, change ecological rule thresholds, deploy the application or
create a public endpoint.

## Implemented

- Added a dedicated Presenter / Judge Walkthrough page at `/presentation`.
- Added local backend readiness, demo preflight, build identity and live/offline
  mode disclosure to the presenter page. The project-runs API now returns each
  run's persisted execution mode so the latest audit is labelled from backend
  state rather than inferred from the current provider configuration.
- The page only links to an active demo project after verifying the
  server-managed `fieldproof_demo` marker and `data_classification=synthetic`.
- Added a 10-scene, 7–8 minute story with speaker narration, proof points,
  previous/next controls, direct project-workspace links, copy/download notes
  and print-friendly output.
- Added Presenter mode entry points in the global sidebar, dashboard and
  Guided demo page.
- Added a skip-to-content link, stronger keyboard focus and reduced-motion
  behaviour, responsive presenter layouts and print styles.
- Added architecture, orchestration, local-demo, judge-walkthrough and
  third-party dependency disclosure documentation.
- Added a dependency-inventory script using the npm lockfile and Python
  distribution metadata available locally. Unknown license metadata is
  explicitly left unknown.
- Documented the reported live `CLEAN-001` positive-control false positive as
  an open quality item; it is not suppressed or represented as a harness bug.

## New source and test files

- `frontend/src/pages/PresentationMode.tsx`
- `frontend/src/pages/PresentationMode.test.tsx`
- `ARCHITECTURE.md`
- `AGENT_ORCHESTRATION.md`
- `JUDGE_WALKTHROUGH.md`
- `LOCAL_DEMO.md`
- `THIRD_PARTY_NOTICES.md`
- `scripts/generate_dependency_inventory.py`
- `tests/test_dependency_inventory.py`

## Acceptance procedure

1. Start the Docker Compose stack locally and sign in.
2. Open `/presentation` and refresh preflight.
3. Verify the page labels Offline scripted versus Live Gemini configured.
4. Create a synthetic demo and confirm Presenter mode links to that project.
5. Confirm a stale or non-synthetic localStorage session is not exposed.
6. Navigate each presenter scene to its corresponding project section and
   confirm the latest audit's Live/Offline label matches its persisted run mode.
7. Copy and download the presenter notes; use Print / Save as PDF if desired.
8. Generate a third-party inventory with
   `python scripts/generate_dependency_inventory.py`.
9. Verify the known `CLEAN-001` finding in the latest live evaluation artifact
   before recording or describing clean-scenario performance.
10. Record the walkthrough using `JUDGE_WALKTHROUGH.md` and actual run data.

## Verification status for this source patch

Python compilation, dependency-inventory generation and TypeScript/TSX syntax
transpilation were checked in the patch-building environment. Full pytest and
Vite typecheck/build were not completed in that environment: backend test
collection requires the project's pinned `google.adk`, and frontend package
installation did not finish before the environment timeout. Run the full
commands locally after applying the patch. This document does not claim a
completed video recording or a successful local golden-path run.
