# FieldProof (Google ADK)

    python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m demo.make_demo
    python -m fieldproof.cli flawed --offline         # no credentials needed
    python -m pytest -q

With Gemini: set GOOGLE_API_KEY, then drop `--offline`, or run `adk web .`, pick `fieldproof`
and send the message `flawed`. Score it with `python evaluate.py 5`.

Your own project: a folder in `demo/projects/` with `project.json`, `report.(md|txt|pdf|docx)`,
`surveys.csv`, `observations.csv`, `boundary.geojson`, `survey_tracks.geojson`, and optionally
`report_boundary.geojson` and `photos/`. Copy the columns from the demo files.

## Layout
- `workflow.py` graph, review loop, approval, code limits on verdicts
- `agents.py` the eight agents
- `checks.py` coverage, timing, methodology, integrity
- `tools.py` read-only agent tools
- `ingest.py`, `store.py`, `report.py`, `schemas.py`, `offline.py`, `cli.py`

## Limits
- `rules.yaml` values are INVENTED. Replace them before any real use.
- Offline mode verdicts are scripted. Real model behaviour must be tested separately.
- No web dashboard or photo EXIF checks. Survey visits come from CSV, not from report text.
- GBIF lookups are off by default and have not been tested.
- Re-audit compares against the last run that a reviewer approved or rejected, not against drafts.
- With a real model, report text and records are sent to Google. Use synthetic or public data.
- `adk web` keeps sessions according to its own settings; approve in the same server session.
# fieldproof
