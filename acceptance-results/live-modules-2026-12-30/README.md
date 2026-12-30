# Live Gemini — Experimental Module Smoke Runs (2026-12-30)

One live audit per experimental survey module, run against the real Gemini
provider using the synthetic evidence packs in `tests/surveys/packs.py`.

- **Model:** `gemini-3.1-flash-lite`
- **Mode:** `offline=False`, `decide=None` — the pipeline never auto-approves;
  every run stopped at the human-review gate (`decision: pending`).
- **Runner:** `scripts/live_validate_modules.py`
- **Snapshots:** one JSON per module (run id, findings, claims, verdicts,
  per-node check statuses).

## Results

| Pack | Module | Run ID | Findings | Claims | Verdicts | Decision |
|---|---|---|---|---|---|---|
| badger | england.badger_sett_survey | dd82506c | 3 | 1 | not_supported | pending |
| bird | england.breeding_bird_site_survey | 01ecc892 | 1 | 1 | supported | pending |
| butterfly | england.butterfly_transect | eb43e32a | 2 | 1 | supported | pending |
| dormouse | england.dormouse_nest_tube | 48193758 | 2 | 1 | not_supported | pending |
| fish | england.freshwater_fish_survey | c04cdbf5 | 2 | 1 | supported | pending |
| gcn | england.gcn_edna | a8fad52d | 2 | 1 | partly_supported | pending |
| macro | england.macroinvertebrate_survey | f024e6be | 2 | 1 | supported | pending |
| otter | england.otter_survey | d79f483e | 2 | 1 | supported | pending |
| pollinator | england.pollinator_survey | 5ff4e720 | 2 | 1 | supported | pending |
| reptile | england.reptile_presence_absence | 76fa52a1 | 2 | 1 | partly_supported | pending |
| vole | england.water_vole_survey | 02b0ac92 | 2 | 1 | supported | pending |

All 11 runs: intake ran, all four deterministic checks ran, claim audit ran,
zero unusable/quota-failed results retained.

## What this does and does not show

- Shows: each module's full agent pipeline executes end-to-end on live
  Gemini, deterministic checks fire, claims receive verdicts, and nothing is
  auto-approved.
- Does **not** show: clean-vs-flawed fixture coverage per module (each pack
  is a single variant), ecological correctness, or rulebook validity.
  Dedicated clean+flawed pairs per module and professional ecologist
  sign-off remain outstanding.
