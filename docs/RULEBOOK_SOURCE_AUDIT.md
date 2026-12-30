# Rulebook source audit

Generated: 2026-12-30T22:23:17+00:00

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
- `BDG-MAPPING-EFFORT` — Bait-marking visits have territory mapping records with provenance
- `BDG-MAPPING-CHRONOLOGY` — Territory mapping start precedes end
- `BDG-MAPPING-COUNT` — Station counts are non-negative integers and checked <= planned
- `BDG-REPORT-EFFORT` — Report states survey effort, conditions or authorisation
- `BDG-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (territory mapping adequacy judgement)
- `BDG-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BDG-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (territory mapping adequacy judgement)
  - Limitation: Territory mapping records (territory_mappings.csv, bait_stations.csv) are now captured and internally checked, but whether the mapping effort was adequate for the sett's territory is a professional judgement for the reviewing ecologist, not a deterministic check.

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
- `BRD-VISIT-TIME` — Visit local times are well-formed, ordered and timezone-referenced
- `BRD-SUNRISE` — Recorded sunrise reconciles with the computed value for the site and date
- `BRD-PLAYBACK` — Playback use is consistent with recorded playback events and references
- `BRD-TIME-DOC` — Sunrise-relative timing and playback detail are documented when available
- `BRD-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BRD-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed
  - Limitation: Whether the recorded within-day timing and playback use satisfy the survey method is a professional judgement for the reviewing ecologist; FieldProof reports the evidence, it does not score it.

## england.butterfly_transect

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `BFT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `BFT-VISIT-DOC` — Visits record surveyor and method
- `BFT-RECORD-DOC` — Records carry the required documentation fields
- `BFT-REPORT-LIMITATIONS` — Report states survey limitations
- `BFT-WEATHER` — Survey conditions are recorded
- `BFT-REPORT-EFFORT` — Report states the transect recording width or section order
- `BFT-SECTION-ORDER` — Transect section orders are unique positive integers, contiguous per transect
- `BFT-SECTION-DATA` — Sections record position/width evidence; counts link per section per visit
- `BFT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (section-design adequacy judgement)
- `BFT-REPORT-ROUTE` — Report states the transect route and its completion
- `BFT-REPORT-ENVIRONMENT` — Report states weather and survey conditions

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `BFT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (section-design adequacy judgement)
  - Limitation: transect_sections.csv and per-section count links are now captured and internally checked, but whether the section design and recording width satisfy the UKBMS method is professional judgement; no width threshold is encoded.

## england.dormouse_nest_tube

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `DOR-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `DOR-VISIT-DOC` — Visits record surveyor and method
- `DOR-RECORD-DOC` — Records carry the required documentation fields
- `DOR-REPORT-LIMITATIONS` — Report states survey limitations
- `DOR-REPORT-LICENCE` — Report states licence or authorisation for dormouse survey work
- `DOR-REPORT-EFFORT` — Report states survey effort, such as visit frequency
- `DOR-HANDLING` — Animals found have a handling-event record
- `DOR-HANDLING-DOC` — Handling events record handler, method and action
- `DOR-HANDLING-LICENCE` — Handling events carry a licence or authorisation reference
- `DOR-HANDLING-CHRONOLOGY` — Handling release timestamps are consistent with the check
- `DOR-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (lawfulness/humaneness judgement of handling)
- `DOR-REPORT-NUTS` — Report states whether nut searches or other methods were used

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `DOR-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (lawfulness/humaneness judgement of handling)
  - Limitation: animal_handling_events.csv now captures handling detail and the checks verify links, licence references, timestamps and outcome completeness, but whether the handling was lawful and humane is professional judgement for the reviewing ecologist.

## england.freshwater_fish_survey

No structural validation problems.

### Sources explicitly unresolved (section/document pending confirmation)

- `FISH-WATER-TEMP` — Environment Agency — Development of best practice for Agency electric fishing operations (SW2-054) (SW2-054); section: fish welfare / water temperature; status: unresolved

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `FISH-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `FISH-VISIT-DOC` — Visits record surveyor and method
- `FISH-RECORD-DOC` — Records carry the required documentation fields
- `FISH-REPORT-LIMITATIONS` — Report states survey limitations
- `FISH-REPORT-LICENCE` — Report states licence or authorisation for electric fishing
- `FISH-EQUIPMENT` — Electric-fishing visits have equipment settings records with provenance
- `FISH-EQUIPMENT-VALUES` — Equipment settings values parse, are in range and calibration precedes the survey
- `FISH-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (equipment adequacy judgement)
- `FISH-REPORT-EFFORT` — Report states survey effort

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `FISH-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (equipment adequacy judgement)
  - Limitation: electrofishing_settings.csv now captures the configuration used and the checks verify presence, numeric validity, calibration chronology and serial consistency, but whether the settings were safe and effective for the conditions is professional judgement; no operating ranges are encoded.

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
- `GCN-SUBSAMPLE-NUMBER` — Sub-sample numbers are unique within a sample
- `GCN-SUBSAMPLE-VOLUME` — Sub-sample volumes parse and are non-negative
- `GCN-SUBSAMPLE-DIST` — Sub-samples record their position around the pond margin
- `GCN-LAB-QC` — Laboratory internal QC evidence is supplied, linked and passing
- `GCN-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (laboratory QC adequacy judgement)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `GCN-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (laboratory QC adequacy judgement)
  - Limitation: edna_subsamples.csv and lab_qc.csv now capture sub-sample spatial distribution and laboratory QC detail, and the checks verify links, uniqueness, volumes and QC outcomes. Whether the laboratory's internal QC was adequate remains professional judgement for the reviewer.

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
- `MAC-EFFORT-VALUES` — Typed effort values are numeric, non-negative and internally coherent
- `MAC-METHOD-SCOPE` — Samples record a method within the rulebook scope (river kick sampling for RIVPACS)
- `MAC-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (effort-regime adequacy judgement)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `MAC-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (effort-regime adequacy judgement)
  - Limitation: sample_effort.csv now records typed quantitative effort and replicate design, and the checks verify numeric validity, replicate coherence, subsample fractions and method scope. Whether the effort regime satisfies the selected LIT 11610 method remains an ecologist judgement.

## england.otter_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `OTT-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `OTT-VISIT-DOC` — Visits record surveyor and method
- `OTT-RECORD-DOC` — Records carry the required documentation fields
- `OTT-REPORT-LIMITATIONS` — Report states survey limitations
- `OTT-REPORT-EFFORT` — Report states survey effort or reach coverage
- `OTT-SIGN-AGE` — Sign age assessments record an attributable assessor and basis
- `OTT-HOLT-EVIDENCE` — Holt checks record signs found and supporting evidence
- `OTT-ASSESSMENT-TIME` — Sign assessments do not predate the sign observation
- `OTT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sign-age/holt adequacy judgement)
- `OTT-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `OTT-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (sign-age/holt adequacy judgement)
  - Limitation: sign_assessments.csv and holt_checks.csv now capture the assessor judgements and the checks verify links, chronology and evidence references, but whether the recorded sign age and holt condition support a survey conclusion remains professional judgement.

## england.pollinator_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `POL-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `POL-VISIT-DOC` — Visits record surveyor and method
- `POL-RECORD-DOC` — Records carry the required documentation fields
- `POL-REPORT-LIMITATIONS` — Report states survey limitations
- `POL-WEATHER` — Survey conditions are recorded
- `POL-REPORT-EFFORT` — Report states the count duration and weather recorded
- `POL-PATCH-VISIT` — Observations and their patch share the same visit
- `POL-PATCH-VALUES` — Patch area and floral-unit counts parse and are non-negative
- `POL-PATCH-DATA` — Patches record target plant, position and floral units; observations link to patches
- `POL-PATCH-LINK` — FIT patch records are reconciled against patch-linked observations
- `POL-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (patch-design adequacy judgement)
- `POL-REPORT-SUBSTRATE` — Report states the flowers or substrates surveyed

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `POL-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (patch-design adequacy judgement)
  - Limitation: fit_patches.csv now records patch position and floral-unit detail and the checks verify links, same-visit consistency and numeric validity, but whether the patch design satisfies the FIT Count method remains professional judgement.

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
- `REP-VISIT-TIME` — Visit local times are well-formed, ordered and timezone-referenced
- `REP-SUNRISE` — Recorded sunrise reconciles with the computed value for the site and date
- `REP-SUNRISE-TIMING` — Visit timing relative to the computed sunrise is reported to the reviewer
- `REP-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (adequacy of within-day timing)

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `REP-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (adequacy of within-day timing)
  - Limitation: Visit times and sunrise references are now optional evidence and their offset is reported for review; whether the within-day timing satisfied the survey method remains a professional judgement.

## england.water_vole_survey

No structural validation problems.

### Timing/methodology rules on the internal FieldProof source (evidence-completeness checks; review whether any encode ecological claims)

- `WVO-CHRONOLOGY` — Visit, record and analysis dates are consistent
- `WVO-VISIT-DOC` — Visits record surveyor and method
- `WVO-RECORD-DOC` — Records carry the required documentation fields
- `WVO-REPORT-LIMITATIONS` — Report states survey limitations
- `WVO-CONDITIONS` — Survey conditions are recorded
- `WVO-REPORT-EFFORT` — Report states survey effort or reach coverage
- `WVO-BANK-SIDE` — Bank assessments record a controlled bank side
- `WVO-BANK-HABITAT` — Bank habitat numeric measures parse with units and observations exist
- `WVO-BANK-SUITABILITY` — Suitability conclusions have an assessor and supporting observations
- `WVO-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bank suitability judgement)
- `WVO-REPORT-EVIDENCE` — Report states the type of field sign recorded

### Protocol conditions explicitly not assessed (professional-judgement limitation)

- `WVO-PROTOCOL-NOT-ASSESSED` — Protocol conditions are not assessed (bank suitability judgement)
  - Limitation: bank_habitat_assessments.csv now records structured bank observations and the checks verify links, vocabularies, units and completeness, but whether the bank is suitable habitat remains professional judgement; no scoring model is encoded.

