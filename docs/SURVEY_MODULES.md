# Survey module implementation report

Status as of 2026-12-30. Every module below is an **evidence-traceability
prototype**: checks verify that records exist, link, are dated consistently
and are reflected in report wording. No module encodes seasons, visit
counts, effort thresholds or other ecological rules, and no rulebook is
professionally verified — all carry `verification_status:
pending_ecologist_review` until a real sign-off is recorded through
`POST /rulebooks/{module}/verification`.

Only `england.nbw` is non-experimental. All other modules are disabled for
new projects unless `FIELDPROOF_EXPERIMENTAL_MODULES=1`.

## Registered modules (12)

| Module | ID | Survey type | Status | Rulebook |
|---|---|---|---|---|
| Night-time bat walkover | `england.nbw` | `NBW` | production path | `fieldproof/rules.yaml` |
| GCN pond eDNA | `england.gcn_edna` | `GCN_EDNA` | experimental | `surveys/rules/gcn_edna.yaml` |
| Reptile presence/absence | `england.reptile_presence_absence` | `REPTILE_PA` | experimental | `surveys/rules/reptiles.yaml` |
| Breeding bird site survey | `england.breeding_bird_site_survey` | `BREEDING_BIRD` | experimental | `surveys/rules/breeding_birds.yaml` |
| Badger sett survey | `england.badger_sett_survey` | `BADGER_SETT` | experimental | `surveys/rules/badgers.yaml` |
| Dormouse nest-tube survey | `england.dormouse_nest_tube` | `DORMOUSE_NT` | experimental | `surveys/rules/dormice.yaml` |
| Otter survey | `england.otter_survey` | `OTTER_SURVEY` | experimental | `surveys/rules/otters.yaml` |
| Water vole survey | `england.water_vole_survey` | `WATER_VOLE` | experimental | `surveys/rules/water_voles.yaml` |
| Butterfly transect survey | `england.butterfly_transect` | `BUTTERFLY_TRANSECT` | experimental | `surveys/rules/butterfly_transects.yaml` |
| Pollinator survey | `england.pollinator_survey` | `POLLINATOR_SURVEY` | experimental | `surveys/rules/pollinators.yaml` |
| Freshwater fish survey | `england.freshwater_fish_survey` | `FRESHWATER_FISH` | experimental | `surveys/rules/freshwater_fish.yaml` |
| Freshwater macroinvertebrate survey | `england.macroinvertebrate_survey` | `MACROINVERTEBRATE` | experimental | `surveys/rules/macroinvertebrates.yaml` |

## Evidence model per module

Prototype modules share `fieldproof/surveys/prototype.py`, which generates
the four deterministic check functions (coverage, timing, methodology,
integrity) from a declarative config:

- **coverage** — required tables non-empty, unit locations usable and
  inside the boundary, every unit checked or explicitly excluded.
- **timing** — visit dates readable and not after the assessment date;
  record dates match their visit; records cannot predate unit
  establishment (e.g. nest-box install, sett confirmation).
- **methodology** — surveyor/method on visits, required documentation
  fields on records, report keyword presence for limitations and
  module-specific disclosures, plus an explicit
  `{PREFIX}-PROTOCOL-NOT-ASSESSED` review finding stating that season,
  effort and protocol conditions were NOT assessed.
- **integrity** — unique IDs, foreign-key linkage, taxon plausibility
  (known-species sets for badger/dormouse/otter/vole; binomial format for
  butterfly/pollinator/fish/macro), whole-number counts, duplicate
  detection, and a critical-severity review whenever detection records
  exist so non-detection wording is checked.

`macroinvertebrates` is bespoke (not factory-built) because its evidence
chain is two-level: reach → visit → sample → identification, including an
analysed-before-sampled chronology check.

## Agent context

All eight agents receive module-specific system prompts via
`surveys/prompts.py` (`module_prompts`): module id, method, jurisdiction,
and a per-module `agent_context` paragraph stating what the evidence can
and cannot support. NBW keeps the original `agents.py` prompts verbatim.

## Synthetic evaluation

`tests/surveys/packs.py` provides a synthetic pack per module;
`scripts/evaluate_modules.py` runs all packs through offline audits and
reports rule coverage, findings by status, verdicts and citation
validity. Latest run (`runs/module-eval/`): all 11 packs approved with
zero failed deterministic findings, zero unresolvable citations and zero
supported-without-evidence verdicts. These are software-behaviour metrics
on synthetic data — not ecological accuracy.

Negative/contradictory/incomplete cases per module live in
`tests/surveys/test_modules.py` (broken links, pre-establishment records,
bad counts, unknown taxa, empty tables, cross-module rule contamination,
absolute-absence guard per module).

## Operator surfaces

- `GET /survey-modules` and `GET /survey-modules/{id}` — module
  descriptions, required files/columns, geo layers, validation status.
- `GET /survey-modules/{id}/template` — per-table accepted CSV headers
  (canonical columns plus aliases); header templates only, no example
  data, no implied thresholds.
- `GET /methodology?module_id=` — rulebook verification status and
  limitations; mirrored in exported reports.
- Readiness (`_inspect_module`) checks required tables/columns/geo
  layers per module and always emits a prototype warning.
- Rulebook sign-off: `verification.py` requires a complete sidecar record
  (reviewer, registration, SHA-256 of the deployed file, admin recorder)
  before `verification_status: verified` is honoured. None exists.

## Explicitly not done (requires humans or external inputs)

- Ecologist review/sign-off of any non-NBW rulebook.
- Methodological thresholds (seasons, visit counts, effort minima) —
  deliberately unencoded pending sourced guidance and review.
- Licensed/reference datasets for the new modules (e.g. PTES dormouse
  NDMP, water vole monitoring exports) — see `KNOWN_LIMITATIONS.md`.
- Docker acceptance run and live-Gemini acceptance — require a running
  Docker daemon / API quota.
