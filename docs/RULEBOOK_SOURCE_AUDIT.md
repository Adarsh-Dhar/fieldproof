# Rulebook source audit

Generated: 2026-12-30T19:06:46+00:00

Scope: the 11 non-NBW survey module rulebooks under `fieldproof/surveys/rules/`. The NBW rulebook (`fieldproof/rules.yaml`) uses its own established per-rule source schema and is not covered by this audit.

Every module remains `pending_ecologist_review`. Nothing in this document constitutes professional ecological sign-off; `verified` source_status means only that the document identity/URL was confirmed, not that the rule is ecologically correct.

## england.badger_sett_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BDG-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `BDG-VISIT-DOC` — Visits record surveyor and method
- `BDG-RECORD-DOC` — Records carry the required documentation fields
- `BDG-REPORT-LIMITATIONS` — Report states survey limitations
- `BDG-METHOD-SCOPE` — Visit methods are recognisable sett-survey methods
- `BDG-SETT-TYPE` — Each sett records its classification (e.g. main, annexe, satellite)
- `BDG-REPORT-EFFORT` — Report states survey effort, conditions or authorisation
- `BDG-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bait-marking territory mapping effort detail)
- `BDG-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BDG-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bait-marking territory mapping effort detail)
  - Limitation: Bait-marking territory mapping effort is not recorded in the evidence schema (sett_checks.csv has no territory-mapping effort fields). Whether mapping effort was adequate is a professional judgement for the reviewing ecologist, not a deterministic check.

## england.breeding_bird_site_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BRD-CHRONOLOGY` — Visit and observation dates are consistent
- `BRD-VISIT-DOC` — Visits record observer and method
- `BRD-COUNT-TYPE` — Count type is explicit
- `BRD-REPORT-LIMITATIONS` — Report states survey limitations
- `BRD-REPORT-CODES` — Report states the source of behaviour codes
- `BRD-REPORT-EFFORT` — Report states visit duration or other survey effort
- `BRD-WEATHER` — Survey conditions are recorded
- `BRD-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BRD-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
  - Limitation: Visit start times relative to sunrise and any playback use are not recorded in the evidence schema; both are professional judgements for the reviewing ecologist, not deterministic checks.

## england.butterfly_transect

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BFT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `BFT-VISIT-DOC` — Visits record surveyor and method
- `BFT-RECORD-DOC` — Records carry the required documentation fields
- `BFT-REPORT-LIMITATIONS` — Report states survey limitations
- `BFT-WEATHER` — Survey conditions are recorded
- `BFT-REPORT-EFFORT` — Report states the transect recording width or section order
- `BFT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (per-section counts and the transect recording width per visit)
- `BFT-REPORT-ROUTE` — Report states the transect route and its completion
- `BFT-REPORT-ENVIRONMENT` — Report states weather and survey conditions

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BFT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (per-section counts and the transect recording width per visit)
  - Limitation: butterfly_counts.csv records per-visit species totals only; there are no per-section count or transect-width fields, so section coverage and recording width cannot be verified deterministically.

## england.dormouse_nest_tube

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `DOR-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `DOR-VISIT-DOC` — Visits record surveyor and method
- `DOR-RECORD-DOC` — Records carry the required documentation fields
- `DOR-REPORT-LIMITATIONS` — Report states survey limitations
- `DOR-REPORT-LICENCE` — Report states licence or authorisation for dormouse survey work
- `DOR-REPORT-EFFORT` — Report states survey effort, such as visit frequency
- `DOR-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (handling of animals found)
- `DOR-REPORT-NUTS` — Report states whether nut searches or other methods were used

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `DOR-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (handling of animals found)
  - Limitation: Handling of any animals found is not recorded in the evidence schema; it is a licensed professional-judgement matter for the reviewing ecologist.

## england.freshwater_fish_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `FISH-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `FISH-VISIT-DOC` — Visits record surveyor and method
- `FISH-RECORD-DOC` — Records carry the required documentation fields
- `FISH-REPORT-LIMITATIONS` — Report states survey limitations
- `FISH-REPORT-LICENCE` — Report states licence or authorisation for electric fishing
- `FISH-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (electrofishing equipment configuration detail)
- `FISH-REPORT-EFFORT` — Report states survey effort

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `FISH-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (electrofishing equipment configuration detail)
  - Limitation: Electrofishing equipment configuration (electrode settings, duty cycle, power output) is not recorded in the evidence schema and cannot be verified deterministically.

## england.gcn_edna

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `GCN-CHRONOLOGY` — Visit, sample and analysis dates are consistent
- `GCN-PROTOCOL-DOC` — Visit records name surveyor and protocol version
- `GCN-CUSTODY` — Samples record sampler and chain of custody
- `GCN-LAB-DOC` — Results record laboratory and report reference
- `GCN-LAB-CONTROLS` — Laboratory control results are available
- `GCN-REPORT-LIMITATIONS` — Report states survey limitations
- `GCN-REPORT-PROTOCOL` — Report documents sample collection, preservation and submission to the laboratory
- `GCN-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sub-sample spatial distribution and laboratory internal QC)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `GCN-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sub-sample spatial distribution and laboratory internal QC)
  - Limitation: Sub-sample spatial distribution and laboratory internal QC are not part of the submitted evidence; only the availability of laboratory control results is checked (GCN-LAB-CONTROLS). Internal laboratory quality control is a professional judgement for the reviewer.

## england.macroinvertebrate_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `MAC-CHRONOLOGY` — Visit, sample and analysis dates are consistent
- `MAC-VISIT-DOC` — Visits record surveyor and method
- `MAC-SAMPLE-DOC` — Samples record sampler and method
- `MAC-LAB-DOC` — Identifications record analyst and reference
- `MAC-REPORT-LIMITATIONS` — Report states survey limitations
- `MAC-REPORT-TAXONOMY` — Report states the taxonomic resolution or identification source
- `MAC-CONDITIONS` — Survey conditions are recorded
- `MAC-EFFORT` — Sample records carry effort fields (habitats, microhabitats, subsamples)
- `MAC-REPORT-EFFORT` — Report states sample effort (habitats sampled, microhabitats, subsamples)
- `MAC-REPORT-INDICES` — Report states the biological quality indices used (e.g. BMWP, ASPT or RIVPACS)
- `MAC-METHOD-SCOPE` — Samples record a method within the rulebook scope (river kick sampling for RIVPACS)
- `MAC-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (kick-sampling effort, fixed-count duration, tolerance detail)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `MAC-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (kick-sampling effort, fixed-count duration, tolerance detail)
  - Limitation: samples.csv records effort only as free text; quantitative effort units, fixed-count duration and subsample tolerance cannot be verified deterministically and remain an ecologist judgement.

## england.otter_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `OTT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `OTT-VISIT-DOC` — Visits record surveyor and method
- `OTT-RECORD-DOC` — Records carry the required documentation fields
- `OTT-REPORT-LIMITATIONS` — Report states survey limitations
- `OTT-REPORT-EFFORT` — Report states survey effort or reach coverage
- `OTT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sign ageing and holt survey detail)
- `OTT-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `OTT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sign ageing and holt survey detail)
  - Limitation: Sign ageing and holt survey detail are not recorded in the evidence schema; sign ageing in particular is an ecological professional judgement, not a deterministic check.

## england.pollinator_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `POL-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `POL-VISIT-DOC` — Visits record surveyor and method
- `POL-RECORD-DOC` — Records carry the required documentation fields
- `POL-REPORT-LIMITATIONS` — Report states survey limitations
- `POL-WEATHER` — Survey conditions are recorded
- `POL-REPORT-EFFORT` — Report states the count duration and weather recorded
- `POL-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (patch position on the flower and floral-unit counts)
- `POL-REPORT-SUBSTRATE` — Report states the flowers or substrates surveyed

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `POL-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (patch position on the flower and floral-unit counts)
  - Limitation: The position of the 50x50 cm patch on the flower and floral-unit counts are not recorded in pollinator_observations.csv, so they cannot be verified deterministically.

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
- `REP-REPORT-EFFORT` — Report states the survey effort
- `REP-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (within-day timing relative to sunrise)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `REP-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (within-day timing relative to sunrise)
  - Limitation: survey_visits.csv may record an optional start_time but carries no solar-time reference; whether within-day timing relative to sunrise was appropriate is a professional judgement for the reviewer.

## england.water_vole_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `WVO-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `WVO-VISIT-DOC` — Visits record surveyor and method
- `WVO-RECORD-DOC` — Records carry the required documentation fields
- `WVO-REPORT-LIMITATIONS` — Report states survey limitations
- `WVO-CONDITIONS` — Survey conditions are recorded
- `WVO-REPORT-EFFORT` — Report states survey effort or reach coverage
- `WVO-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bank habitat suitability detail)
- `WVO-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `WVO-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bank habitat suitability detail)
  - Limitation: Bank habitat suitability detail is not recorded in the evidence schema; assessing habitat suitability is an ecological judgement for the reviewing ecologist.

