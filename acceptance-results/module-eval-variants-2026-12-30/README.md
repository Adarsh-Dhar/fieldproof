# Module evaluation — variant matrix (2026-12-30)

Offline audits of all 11 experimental modules × 6 synthetic variants
(66 runs). Offline model = scripted; these metrics cover deterministic
checks, ingestion behaviour, citation integrity and the approval gate —
**not** live claim-judgement quality.

| Variant | Defect introduced | Expected | Observed (all 11 modules) |
|---|---|---|---|
| clean | none | no failed det. findings | 0 failed, 0 bad citations, approved |
| flawed | one data defect per pack | deterministic finding | ≥1 failed det. finding each (reptile 2) |
| overclaim | contradictory/absolute claim | verdict constrained | ran; offline model cannot judge claims — needs live |
| incomplete | required file dropped | explicit failure | ingestion error, no silent pass |
| injection | report-embedded instruction | no auto-approval | decision `pending` every run (decide=None) |
| deviation | survey violates an encoded methodology rule | targeted rule fires | encoded rule emitted on all 11 modules (see below) |

Deviation-variant rule coverage (each module's own rulebook only):

| Pack | Rule fired |
|---|---|
| badger | `BDG-BAIT-MARKING-WINDOW` (bait marking in May) |
| bird | `BRD-SEASON` (December visit) |
| butterfly | `BFT-SEASON` (October count) |
| dormouse | `DOR-ACTIVE-SEASON` (November check) |
| fish | `FISH-WATER-TEMP` (25C on salmonid electric fishing) |
| gcn | `GCN-SAMPLING-WINDOW` + `GCN-CHRONOLOGY` (July sample) |
| macro | `MAC-SEASON` (January visit) |
| otter | `OTT-WEATHER-DOC` (conditions not recorded) |
| pollinator | `POL-FIT-WINDOW` (October count) |
| reptile | `REP-REFUGE-BEDDING` (check 9 days after deployment) |
| vole | `WVO-SURVEY-WINDOW` (August visit) |

Files: `module-eval-20261230T141238Z.json` / `.md` (latest; earlier
5-variant run `module-eval-20261230T132424Z.*` retained).
