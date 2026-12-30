# Survey module implementation report

Status as of 2026-12-31. The 11 non-NBW modules are **sourced-check
prototypes**: alongside the shared evidence-traceability checks they
encode module-specific deterministic and review checks drawn from named
guidance documents, plus optional structured evidence tables (territory
mapping, playback events, transect sections, handling events,
electrofishing settings, eDNA subsamples and lab QC, sample effort, sign
ageing, holt checks, FIT patches and bank habitat assessments). Each
encoded check cites its source in the module code and in
`fieldproof/surveys/rules/*.yaml`, and `implementation.code_ref` /
`test_ref` entries are verified by `validate_rulebook`. Provisional
thresholds are emitted as review-required findings, never hard failures.
No rulebook is professionally verified — all carry `verification_status:
pending_ecologist_review` until a real sign-off is recorded through
`POST /rulebooks/{module}/verification`.

`GET /survey-modules` reports `methodology_checks_status` per module:

- `implemented` — every methodology-category rule in the rulebook is
  encoded (only `england.nbw`, whose legacy rulebook has no unassessed
  rules).
- `partial` — methodology checks are encoded but at least one rule is
  explicitly `not_assessed` (all 11 prototype modules; see the table
  below).
- `not_implemented` — no methodology checks encoded (none currently).

Only `england.nbw` is non-experimental. All other modules are disabled
for new projects unless `FIELDPROOF_EXPERIMENTAL_MODULES=1`.

## Registered modules (12)

| Module | ID | Survey type | Methodology status | Rulebook |
|---|---|---|---|---|
| Night-time bat walkover | `england.nbw` | `NBW` | implemented | `fieldproof/rules.yaml` |
| GCN pond eDNA | `england.gcn_edna` | `GCN_EDNA` | partial | `surveys/rules/gcn_edna.yaml` |
| Reptile presence/absence | `england.reptile_presence_absence` | `REPTILE_PA` | partial | `surveys/rules/reptiles.yaml` |
| Breeding bird site survey | `england.breeding_bird_site_survey` | `BREEDING_BIRD` | partial | `surveys/rules/breeding_birds.yaml` |
| Badger sett survey | `england.badger_sett_survey` | `BADGER_SETT` | partial | `surveys/rules/badgers.yaml` |
| Dormouse nest-tube survey | `england.dormouse_nest_tube` | `DORMOUSE_NT` | partial | `surveys/rules/dormice.yaml` |
| Otter survey | `england.otter_survey` | `OTTER_SURVEY` | partial | `surveys/rules/otters.yaml` |
| Water vole survey | `england.water_vole_survey` | `WATER_VOLE` | partial | `surveys/rules/water_voles.yaml` |
| Butterfly transect survey | `england.butterfly_transect` | `BUTTERFLY_TRANSECT` | partial | `surveys/rules/butterfly_transects.yaml` |
| Pollinator survey | `england.pollinator_survey` | `POLLINATOR_SURVEY` | partial | `surveys/rules/pollinators.yaml` |
| Freshwater fish survey | `england.freshwater_fish_survey` | `FRESHWATER_FISH` | partial | `surveys/rules/freshwater_fish.yaml` |
| Freshwater macroinvertebrate survey | `england.macroinvertebrate_survey` | `MACROINVERTEBRATE` | partial | `surveys/rules/macroinvertebrates.yaml` |

## Shared check engine

Prototype modules share `fieldproof/surveys/prototype.py`, which
generates the four deterministic check functions (coverage, timing,
methodology, integrity) from a declarative config, plus per-module
`extra_checks` for sourced protocol rules:

- **coverage** — required tables non-empty, unit locations usable and
  inside the boundary, every unit checked or explicitly excluded.
- **timing** — visit dates readable and not after the assessment date;
  record dates match their visit; records cannot predate unit
  establishment (e.g. nest-box install, sett confirmation).
- **methodology** — surveyor/method on visits, required documentation
  fields on records, report keyword presence for limitations and
  module-specific disclosures, module-specific sourced checks, plus an
  explicit `{PREFIX}-PROTOCOL-NOT-ASSESSED` review finding naming the
  protocol detail that remains unassessed.
- **integrity** — unique IDs, foreign-key linkage, taxon plausibility
  (known-species sets for badger/dormouse/otter/vole; binomial format for
  butterfly/pollinator/fish/macro), whole-number counts, duplicate
  detection, and a critical-severity review whenever detection records
  exist so non-detection wording is checked.

`macroinvertebrates`, `gcn_edna` and `reptiles` are bespoke (not
factory-built) because their evidence chains differ: macro has a
two-level reach → visit → sample → identification chain; GCN eDNA has a
pond → visit → sample → laboratory-result chain; reptiles track refuges
separately from visits.

## Module-specific encoded checks

Each entry lists the sourced checks beyond the shared engine. All are
review-severity unless noted; sources are cited in the module docstrings
and rulebook `source` blocks.

- **Badger sett survey** — bait-marking visits restricted to the NE
  standing-advice windows (Feb–Apr, Oct–Nov); visit methods must be
  recognised sett-survey methods; every sett must record its
  classification (main/annexe/satellite).
- **Breeding bird site survey** — BSG breeding-season window
  (mid-March–early July); Bird Survey Guidelines six-visit expectation
  (shortfall is a review item); conditions recorded.
- **Butterfly transect (UKBMS)** — main transect season April–September;
  weekly visit-frequency expectation; UKBMS G1 weather criteria
  (13 °C+ with sunshine, or >17 °C, never rain).
- **Dormouse nest tubes (PTES)** — active season May–October; ~50-tube
  minimum flagged as review; ~fortnightly check interval per box;
  disturbance-licence reference required on visits with tube checks.
- **Freshwater fish (electrofishing only)** — EA water-temperature
  guidance (preferred 10–15 °C salmonids / 10–20 °C coarse; interim
  18 °C/20 °C ceilings coded pending ecologist confirmation);
  effort and authorisation required on electric-fishing records.
- **GCN pond eDNA (WC1067/NECR476)** — sampling window 15 Apr–30 Jun;
  one sample per pond per season; ~10-working-day lab turnaround;
  20 × 30 mL pooled sub-samples with ethanol preservation; prescribed
  laboratory method recorded; laboratory control results present.
- **Macroinvertebrates (EA LIT 11610, RIVPACS scope)** — winter visits
  flagged; spate/rain conditions flagged; effort field required on
  samples; method must be a recognised LIT 11610 river method;
  analysed-before-sampled chronology.
- **Otter survey** — survey conditions documented; IN112 guidance:
  visits during/after heavy rain or flooding flagged.
- **Water vole survey** — NE standing-advice planning window
  (mid-April–September) for all methods; PTES NWVMP programme checks
  (15 Apr–15 Jun window, no rain/flooding, one bank of a 500 m transect,
  ~45–60 min duration) gated to visits whose method selects NWVMP
  monitoring.
- **Pollinator FIT Count (UKPoMS)** — FIT window 1 Apr–30 Sep; weather
  criteria (13 °C+ sunny / 15 °C+ cloudy; no rain or strong wind);
  10-minute count duration and 50×50 cm patch size verified where
  recorded.
- **Reptile presence/absence** — NE standing-advice survey window
  (April–mid-October); refuge bedding period (checks ≥14 days after
  deployment); recorded temperature <10 °C or missing flagged.

## Explicitly not assessed (professional-judgement limitations)

Each module keeps exactly one `{PREFIX}-PROTOCOL-NOT-ASSESSED` rule
(`rule_type: not_assessed`, `implementation.status: not_encoded`) for
protocol detail the evidence schema cannot support. These are surfaced
as review findings on every run and are documented, with the reason,
under `note:` in each rulebook and in `docs/RULEBOOK_SOURCE_AUDIT.md`:

| Module | Unassessed requirement |
|---|---|
| Badgers | Bait-marking territory mapping effort detail |
| Birds | Visit start times relative to sunrise; playback use |
| Butterflies | Per-section counts and transect recording width per visit |
| Dormice | Handling of animals found |
| Fish | Electrofishing equipment configuration detail |
| GCN eDNA | Sub-sample spatial distribution; laboratory internal QC |
| Macroinvertebrates | Kick-sampling effort units, fixed-count duration, tolerance detail |
| Otters | Sign ageing and holt survey detail |
| Pollinators | Patch position on the flower; floral-unit counts |
| Reptiles | Within-day timing relative to sunrise |
| Water voles | Bank habitat suitability detail |

These remain open items for the ecologist reviewer: either the evidence
schema must be extended to capture the data, or a professional must
assess it manually. They are deliberately not encoded as deterministic
checks — the required inputs are absent or the judgement is ecological.

## Agent context

All eight agents receive module-specific system prompts via
`surveys/prompts.py` (`module_prompts`): module id, method, jurisdiction,
and a per-module `agent_context` paragraph stating what the evidence can
and cannot support. NBW keeps the original `agents.py` prompts verbatim.

## Synthetic evaluation

`tests/surveys/packs.py` provides a synthetic pack per module across
seven variants (clean, flawed, overclaim, incomplete, injection,
deviation, contradictory);
`scripts/evaluate_modules.py` runs all packs through offline audits and
reports rule coverage, findings by status, verdicts and citation
validity. No variant is auto-approved — every completed run ends pending
at the human-review gate, and evidence sets that fail readiness are
recorded as protective blocks. These are software-behaviour metrics on
synthetic data — not ecological accuracy.

Negative/contradictory/incomplete cases per module live in
`tests/surveys/test_modules.py` (broken links, pre-establishment records,
bad counts, unknown taxa, empty tables, cross-module rule contamination,
absolute-absence guard per module).

## Operator surfaces

- `GET /survey-modules` and `GET /survey-modules/{id}` — module
  descriptions, required files/columns, geo layers, validation status,
  and `methodology_checks_status` / `source_coverage_status`.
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

- Ecologist review/sign-off of any non-NBW rulebook, including review of
  the encoded sourced checks and the 11 documented not-assessed
  limitations above.
- Evidence-schema extensions needed to close the 11 not-assessed gaps
  (e.g. per-section butterfly counts, electrofishing equipment fields,
  dormouse handling records).
- Licensed/reference datasets for the new modules (e.g. PTES dormouse
  NDMP, water vole monitoring exports) — see `KNOWN_LIMITATIONS.md`.
- Docker acceptance run and live-Gemini acceptance — require a running
  Docker daemon / API quota.
