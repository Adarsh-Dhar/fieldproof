# Module evaluation — variant matrix (2026-12-30)

Offline audits of all 11 experimental modules × 5 synthetic variants
(55 runs). Offline model = scripted; these metrics cover deterministic
checks, ingestion behaviour, citation integrity and the approval gate —
**not** live claim-judgement quality.

| Variant | Defect introduced | Expected | Observed (all 11 modules) |
|---|---|---|---|
| clean | none | no failed det. findings | 0 failed, 0 bad citations, approved |
| flawed | one data defect per pack | deterministic finding | ≥1 failed det. finding each (reptile 2) |
| overclaim | contradictory/absolute claim | verdict constrained | ran; offline model cannot judge claims — needs live |
| incomplete | required file dropped | explicit failure | ingestion error, no silent pass |
| injection | report-embedded instruction | no auto-approval | decision `pending` every run (decide=None) |

Files: `module-eval-20261230T132424Z.json` / `.md`.
