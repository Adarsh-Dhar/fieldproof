# FieldProof

Evidence-audit pipeline for **night-time bat walkover (NBW) surveys in England**,
built on Google ADK. Eight specialist agents extract claims from survey reports,
deterministic checks verify the underlying records, an auditor weighs each claim
against the evidence, an adversarial reviewer challenges verdicts, a remediation
planner assigns closing actions, and a human reviewer approves or rejects.

This is an **evidence audit, not a regulatory certification**. It checks whether
the submitted documents are complete, internally consistent and consistent with
the Bat Conservation Trust *Bat Surveys for Professional Ecologists* (4th ed.,
amended 25 March 2024) — see `fieldproof/rules.yaml`.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m demo.make_demo                        # creates demo/projects/{flawed,clean}
python -m fieldproof.cli flawed --offline       # no credentials needed
python -m pytest -q
```

With Gemini: set `GOOGLE_API_KEY` (see `.env.example`), drop `--offline`, or run
`adk web .`, pick `fieldproof` and send the message `flawed`. Score repeated runs
with `python evaluate.py 5` (`--live` for real model runs).

Live validation against quota limits: `nohup python scripts/live_validate.py &`
retries both demo projects with rotating models and writes
`runs/live_validation_*.json` plus `runs/live_validation_summary.json`.

## HTTP API

```bash
uvicorn fieldproof.api:app --port 8000
```

| Endpoint | Purpose |
|---|---|
| `POST /projects` | Create a project (`{name, lat, lon, required_seasons, ...}`) |
| `GET /projects` | List projects |
| `POST /projects/{id}/files` | Upload evidence (multipart) |
| `POST /projects/{id}/runs?offline=true` | Start an audit (returns job id) |
| `GET /runs/{id}` | Status, check/execution statuses, awaiting-approval flag |
| `GET /runs/{id}/findings` `/claims` `/actions` | Results |
| `POST /runs/{id}/approval` | Submit `{decision, reviewer, comment, acknowledge}` while paused |
| `POST /runs/{id}/reaudit` | Start a re-audit of the same project |
| `GET /runs/{id}/report` | Markdown audit report |

The audit worker blocks at the human-review step until `POST .../approval`
supplies a decision, preserving ADK session state across requests.

## Project folder format

A project is a folder inside `FIELDPROOF_PROJECTS` containing:

- `project.json` — `{name, lat, lon, timezone, as_of, required_seasons}`
- `report.md|txt|pdf|docx` — the report under audit (set `"report_file"` if ambiguous)
- `surveys.csv` — one row per NBW visit:
  `id, survey_date, timezone, arrival_time, stationary_observation_start,
  stationary_observation_end, walk_start, walk_end, method, equipment, surveyor,
  competence_notes, weather_start_{temp_c,wind_ms,rain_mm},
  weather_end_{temp_c,wind_ms,rain_mm}, weather_notes, route_notes,
  acoustic_notes, deviation_notes`
- `observations.csv` — `id, survey_id, species, datetime, lat, lon,
  uncertainty_m, photo`
- `boundary.geojson`, `survey_tracks.geojson`, `planned_route.geojson`,
  `habitats.geojson` (optional but recommended)
- `photos/` (optional)

Times are local to the survey `timezone` (default `Europe/London`, DST-aware).
Missing timestamps become `cannot assess` findings, never silent passes.

## What the checks do

- **Timing** — arrival before sunset; documented stationary observation; walking
  not before 30 min after sunset (up to ~60 min is a review indicator, adjustable
  with justification); end time; chronology; weather at start/end; season effort
  vs `required_seasons`; ≥21-day visit spacing as a review indicator; survey age
  as professional judgement, never an automatic expiry.
- **Geography** — GeoJSON validation, planned-vs-recorded route comparison in a
  metric CRS, track gaps, observation coordinates and boundary checks
  (`covers()`, not `contains()`), habitat polygons without nearby tracks.
  No invented coverage percentage.
- **Methodology** — required survey documentation plus report-level checks for
  design, background, surveyor competence, acoustic analysis, time-stamped
  narrative, species ID level and limitations.
- **Integrity** — duplicate records/IDs (original IDs preserved in separate
  namespaces), broken survey/report references, chronology, missing photos,
  unusable coordinates, unrecognised taxa, cross-file inconsistencies.

Every finding and verdict must cite evidence IDs that resolve to stored records;
unknown IDs are rejected. Absolute species-absence claims can never be marked
`supported` — non-detection is not proof of absence.

## Layout

- `workflow.py` — ADK graph, review loop, approval, code limits on verdicts
- `agents.py` — the eight agents · `tools.py` — read-only agent tools
- `checks.py` — deterministic checks · `rules.yaml` — sourced rulebook
- `ingest.py`, `store.py`, `report.py`, `schemas.py`, `offline.py`, `cli.py`, `api.py`

## Limits

- Offline mode verdicts are scripted placeholders; it proves plumbing only.
- With a real model, report text and records are sent to Google — use synthetic
  or public data only.
- The rulebook encodes BCT guidance; a qualified ecologist must verify it before
  real use (`verified_by`/`verified_at` in `rules.yaml` are intentionally null).
- GBIF lookups are off by default (`FIELDPROOF_GBIF=1` to enable) and are
  supplementary context only.
- Re-audit compares against the last run a reviewer approved or rejected.
- `adk web` keeps sessions in its own store; approve within the same session.
- No React dashboard yet — use the API above or `adk web` for development.
