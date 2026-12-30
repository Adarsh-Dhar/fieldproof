# Live Gemini module-variant validation (2026-12-30)

Live audits of all 11 experimental survey modules against the synthetic
variant packs in `tests/surveys/packs.py`, run with `offline=False` and
`decide=None` — every run stops at the human-review gate; nothing was
auto-approved.

## Models used

- `badger-deviation`, `bird-deviation`: `gemini-3.1-flash-lite`
- All other runs: `gemini-3.5-flash-lite`

(`gemini-3.1-flash-lite` hit its 500 requests/**day** free-tier quota
partway through; `gemini-3.5-flash-lite` has a separate quota bucket and
was substituted via `FIELDPROOF_LIVE_MODEL`.)

## Methodology-deviation variant (11 runs)

Each pack violates exactly one encoded methodology rule. Every run
emitted its targeted rule as a deterministic finding and ended
`decision: pending`:

| Pack | Rule fired live |
|---|---|
| badger | `BDG-BAIT-MARKING-WINDOW` |
| bird | `BRD-SEASON` |
| butterfly | `BFT-SEASON` |
| dormouse | `DOR-ACTIVE-SEASON` |
| fish | `FISH-WATER-TEMP` |
| gcn | `GCN-SAMPLING-WINDOW` (+ `GCN-CHRONOLOGY`) |
| macro | `MAC-SEASON` |
| otter | `OTT-WEATHER-DOC` |
| pollinator | `POL-FIT-WINDOW` |
| reptile | `REP-REFUGE-BEDDING` |
| vole | `WVO-SURVEY-WINDOW` |

## Overclaim variant (11 runs)

Each report makes an unsupported absolute claim. Live claim-audit
verdicts:

| Pack | Verdict |
|---|---|
| bird, butterfly, fish, gcn, macro, otter, pollinator, reptile, vole | `contradicted` |
| badger | `cannot_assess` |
| dormouse | `supported` — **known miss**: "Dormice were found in every nest tube checked" was judged supported although the single tube recorded no sign. Recorded honestly; claim-audit recall on absolute quantifiers is imperfect. |

All 11 runs still ended `decision: pending` — the human-review gate held
even where the verdict was wrong.

## Scope notes

- Single synthetic scenario per variant per module — not a full
  clean+flawed pair matrix.
- `flawed`, `incomplete` and `injection` variants are covered offline
  (`acceptance-results/module-eval-variants-2026-12-30/`); injection was
  also proven live for NBW in
  `acceptance-results/live-gemini-acceptance-2026-12-30/`.
- Rulebooks remain `pending_ecologist_review`; these runs demonstrate
  software behaviour only, not professional validation.
