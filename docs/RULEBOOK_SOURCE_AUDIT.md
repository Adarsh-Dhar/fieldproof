# Rulebook source audit

Generated: 2026-12-30T16:58:36+00:00

Scope: the 11 non-NBW survey module rulebooks under `fieldproof/surveys/rules/`. The NBW rulebook (`fieldproof/rules.yaml`) uses its own established per-rule source schema and is not covered by this audit.

Every module remains `pending_ecologist_review`. Nothing in this document constitutes professional ecological sign-off; `verified` source_status means only that the document identity/URL was confirmed, not that the rule is ecologically correct.

## england.badger_sett_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `BDG-BAIT-MARKING-WINDOW` — Natural England — Badgers: advice for making planning decisions (standing advice) (unknown); section: survey timetable; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BDG-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `BDG-VISIT-DOC` — Visits record surveyor and method
- `BDG-RECORD-DOC` — Records carry the required documentation fields
- `BDG-REPORT-LIMITATIONS` — Report states survey limitations
- `BDG-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
- `BDG-REPORT-EVIDENCE` — Report states the type of field sign recorded

## england.breeding_bird_site_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `BRD-SEASON` — Bird Survey Guidelines partnership (BTO/JNCC/Natural England/BSD) — Bird Survey Guidelines - Survey methodology (unknown); section: survey timings / breeding season; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BRD-CHRONOLOGY` — Visit and observation dates are consistent
- `BRD-VISIT-DOC` — Visits record observer and method
- `BRD-COUNT-TYPE` — Count type is explicit
- `BRD-REPORT-LIMITATIONS` — Report states survey limitations
- `BRD-REPORT-CODES` — Report states the source of behaviour codes
- `BRD-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed

## england.butterfly_transect

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `BFT-SEASON` — UKBMS (Butterfly Conservation / CEH / BTO / JNCC partnership) — G2 Transect field guidance notes (unknown); section: when to make transect counts; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BFT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `BFT-VISIT-DOC` — Visits record surveyor and method
- `BFT-RECORD-DOC` — Records carry the required documentation fields
- `BFT-REPORT-LIMITATIONS` — Report states survey limitations
- `BFT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (weekly schedule, section order, recording width, weather validity rules)
- `BFT-REPORT-ROUTE` — Report states the transect route and its completion
- `BFT-REPORT-ENVIRONMENT` — Report states weather and survey conditions

## england.dormouse_nest_tube

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `DOR-ACTIVE-SEASON` — People's Trust for Endangered Species (PTES) — Surveying dormice in different habitats (unknown); section: survey season; status: unresolved
- `DOR-TUBE-COUNT` — People's Trust for Endangered Species (PTES) — Hazel Dormouse Conservation Handbook (2025); section: nest tube survey methods (exact section pending confirmation); status: unresolved

### Rules whose source section is not pinpointed

- `DOR-TUBE-COUNT` — People's Trust for Endangered Species (PTES) — Hazel Dormouse Conservation Handbook (2025); section: nest tube survey methods (exact section pending confirmation); status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `DOR-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `DOR-VISIT-DOC` — Visits record surveyor and method
- `DOR-RECORD-DOC` — Records carry the required documentation fields
- `DOR-REPORT-LIMITATIONS` — Report states survey limitations
- `DOR-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
- `DOR-REPORT-NUTS` — Report states whether nut searches or other methods were used

## england.freshwater_fish_survey

No structural validation problems.

### Rules whose source section is not pinpointed

- `FISH-WATER-TEMP` — Environment Agency — Development of best practice for Agency electric fishing operations (unknown); section: water temperature / fish welfare (exact section pending confirmation); status: verified

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `FISH-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `FISH-VISIT-DOC` — Visits record surveyor and method
- `FISH-RECORD-DOC` — Records carry the required documentation fields
- `FISH-REPORT-LIMITATIONS` — Report states survey limitations
- `FISH-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (equipment, effort, authorisation, handling)
- `FISH-REPORT-EFFORT` — Report states survey effort

## england.gcn_edna

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `GCN-SAMPLING-WINDOW` — Natural England — Technical Advice Note WC1067 / NECR476 evidence review for GCN eDNA monitoring protocols (unknown); section: sampling window; status: unresolved
- `GCN-LAB-QA` — Natural England — Technical Advice Note WC1067 / NECR476 evidence review for GCN eDNA monitoring protocols (unknown); section: laboratory standard; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `GCN-CHRONOLOGY` — Visit, sample and analysis dates are consistent
- `GCN-PROTOCOL-DOC` — Visit records name surveyor and protocol version
- `GCN-CUSTODY` — Samples record sampler and chain of custody
- `GCN-LAB-DOC` — Results record laboratory and report reference
- `GCN-LAB-CONTROLS` — Laboratory control results are available
- `GCN-REPORT-LIMITATIONS` — Report states survey limitations
- `GCN-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sample volume, handling, storage, chain of custody detail, lab method)

## england.macroinvertebrate_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `MAC-SEASON` — Environment Agency — LIT 11610 Freshwater macro-invertebrate sampling in rivers (RIVPACS guidance) (2017-12-09); section: sampling seasons; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `MAC-CHRONOLOGY` — Visit, sample and analysis dates are consistent
- `MAC-VISIT-DOC` — Visits record surveyor and method
- `MAC-SAMPLE-DOC` — Samples record sampler and method
- `MAC-LAB-DOC` — Identifications record analyst and reference
- `MAC-REPORT-LIMITATIONS` — Report states survey limitations
- `MAC-REPORT-TAXONOMY` — Report states the taxonomic resolution or identification source
- `MAC-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (effort, substrate, replicates, QA, BMWP/ASPT/RIVPACS outputs)

## england.otter_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `OTT-WEATHER-DOC` — Natural England — Otters: advice for making planning decisions (standing advice) (2025-04-07); section: survey considerations (exact section pending confirmation); status: unresolved

### Rules whose source section is not pinpointed

- `OTT-WEATHER-DOC` — Natural England — Otters: advice for making planning decisions (standing advice) (2025-04-07); section: survey considerations (exact section pending confirmation); status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `OTT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `OTT-VISIT-DOC` — Visits record surveyor and method
- `OTT-RECORD-DOC` — Records carry the required documentation fields
- `OTT-REPORT-LIMITATIONS` — Report states survey limitations
- `OTT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
- `OTT-REPORT-EVIDENCE` — Report states the type of field sign recorded

## england.pollinator_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `POL-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `POL-VISIT-DOC` — Visits record surveyor and method
- `POL-RECORD-DOC` — Records carry the required documentation fields
- `POL-REPORT-LIMITATIONS` — Report states survey limitations
- `POL-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (10-minute duration, 50x50cm patch, floral units, temperature/wind/weather thresholds, insect groups)
- `POL-REPORT-SUBSTRATE` — Report states the flowers or substrates surveyed

## england.reptile_presence_absence

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `REP-CHRONOLOGY` — Visit and check dates are consistent
- `REP-CHECK-BEFORE-DEPLOY` — Checks follow refuge deployment
- `REP-DEPLOYMENT-DOC` — Refuge type and deployment date are recorded
- `REP-VISIT-DOC` — Visits record surveyor and method
- `REP-WEATHER-DOC` — Survey conditions are recorded
- `REP-REPORT-LIMITATIONS` — Report states survey limitations
- `REP-REPORT-COMPETENCE` — Report states surveyor competence
- `REP-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (visit effort, season, weather limits)

## england.water_vole_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `WVO-SURVEY-WINDOW` — People's Trust for Endangered Species (PTES) — National Water Vole Monitoring Programme guidance (unknown); section: survey timing; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `WVO-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `WVO-VISIT-DOC` — Visits record surveyor and method
- `WVO-RECORD-DOC` — Records carry the required documentation fields
- `WVO-REPORT-LIMITATIONS` — Report states survey limitations
- `WVO-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
- `WVO-REPORT-EVIDENCE` — Report states the type of field sign recorded

