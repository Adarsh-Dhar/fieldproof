# Biodiversity data sources

FieldProof's external reference pack (`reference_data/`) supplies
**contextual** biodiversity lookups — e.g. "are there known records of
this species near this site?" Records are never treated as project
survey evidence (`not_project_survey_evidence` is enforced in the
schema). The authoritative machine-readable registry is
`reference_data/sources.json` + `reference_data/source_inventory.csv`;
per-source licence/attribution text travels with every record.

## Source families

| Family | Examples | Access | Licence posture |
|---|---|---|---|
| GBIF-mediated copies | PTES dormouse/water-vole public occurrences, NRW NPAP | Open API/download | Varies per dataset — classified per record |
| NBN Atlas | Nearby-occurrence API lookups | API, location-specific, terms-gated | NBN terms; disabled unless `FIELDPROOF_NBN_ENABLED=1` |
| Government open data | Natural England GCN surveys, EA fish/invertebrate datasets, UKCEH pollinator surveys | Open download (OGL) | Open Government Licence variants |
| Restricted / request-based | BTO WeBS detailed counts, BTO raw data, PTES programmes | Data request / authenticated export | `data_request_required` — never auto-downloaded |
| ARG UK Record Pool | Amphibian & reptile records | Authenticated CSV export | CC BY-NC 4.0 — **non-commercial**; commercial-use paths blocked |
| Survey metrics | NWBS bat metrics, UKBMS indices | Open download | OGL / attribution variants |

## Licence enforcement

`fieldproof/biodiversity/licensing.py` classifies each record's licence
text conservatively:

- `permissive` / `attribution_required` — display and export allowed
  with attribution string (`attribution_for()`).
- `review_required` — missing/unrecognised licence text; surfaced to the
  user, blocked from commercial-use claims.
- `restricted` — blocked.

A dataset-level boolean can never override an unrecognised per-record
licence. Commercial-use gating consults both record- and
dataset-level fields (`commercial_use_allowed`,
`dataset_commercial_use_allowed`, `commercial_use_provenance`).

## Acquisition and refresh

```bash
python reference_data/download_sources.py --all-open   # open sources only
python reference_data/normalize_sources.py
python reference_data/import_into_sqlite.py            # -> fieldproof_reference_data.sqlite
python reference_data/validate_pack.py                 # integrity + licence audit
```

- `download_sources.py` never bypasses access controls: authenticated or
  request-required sources are recorded as such in
  `reports/data_acquisition_status.json` and skipped.
- `validate_pack.py` checks schema conformance, licence classification
  coverage and referential integrity; CI does not run live downloads.
- The NBN adapter additionally requires `--accept-nbn-terms` acknowledgement
  and a project location (`--nbn-lat/--nbn-lon`); see
  `reference_data/bootstrap_reference_data.py`.

## Redistribution

- This repository and its backups contain the **derived** reference DB,
  source inventory, manifests, acquisition status and licence metadata —
  not raw third-party payloads (`reference_data/raw/` is git-ignored and
  excluded from backups; see `docs/BACKUP.md`).
- Before redistributing any derived dataset commercially, re-check each
  source's licence in `sources.json`/`access_ledger.json`; several
  sources are non-commercial or attribution-only.
