# Real Biodiversity Data Integration

## Summary

FieldProof now has a **reference-data integration pack** under `reference_data/`. It registers authoritative public sources and gives the project a consistent, provenance-preserving import format. It does not enable multi-species ecological auditing by itself; the application remains England NBW-only until the survey-module refactor is implemented.

## Why reference data is separate from survey evidence

NBN observations, government monitoring datasets, volunteer counts and historic national surveys are contextual information collected by other people for other purposes. They must not be stored as if they were first-hand observations from the current project. The new `ExternalReferenceRecord` schema therefore records the provider, dataset, source-record ID, event dates, taxonomy, location precision, verification state, licence, attribution, retrieval date and limitations, while setting `not_project_survey_evidence=true`.

## Integration architecture

```text
Official dataset portals / NBN Atlas API
                  |
                  v
     reference_data/sources.json
                  |
        download_sources.py
        download_nbn_occurrences.py
                  |
                  v
       reference_data/raw/<source_id>/
                  |
          normalize_sources.py
                  |
                  v
 reference_data/normalized/reference_records.csv
                  |
                  v
Future DB table: external_reference_records
                  |
                  v
Project-linked Biodiversity Intelligence view
```

## Normalized schema

See `reference_data/schemas/external_reference_record.schema.json`. Key fields include:

- `record_id`, `source_id`, `source_record_id`
- `source_provider`, `dataset_title`, `record_kind`
- `taxon_group`, `scientific_name`, `common_name`, `taxon_rank`
- event dates, occurrence status, basis of record and verification status
- quantity/activity metric and sampling effort
- WGS84 latitude/longitude where supplied or safely transformed, original easting/northing, spatial reference, coordinate uncertainty and geometry semantics
- licence, licence URL, attribution, dataset URL, record URL, raw properties, source file/row and retrieval date
- `not_project_survey_evidence=true`

The normalizer keeps raw source properties in `raw_properties_json` and original data under `raw/`. It also marks partial publisher previews using `is_preview_record=true`; these must never be mistaken for complete datasets. Darwin Core `occurrence.txt` is supported as a tab-delimited source member. XLSX is supported with optional `openpyxl`, legacy XLS with optional `xlrd`; shapefiles are not parsed by this starter importer. Source-specific joins and units must be checked against the publisher's metadata before scientific analysis.

## Populated dataset (real downloads)

The populated workspace contains **581,022 normalized reference rows across
21 datasets with imported records** (26 registered sources), imported into a
~1.8 GB SQLite database. The count includes survey measurements, monitoring
sites, taxonomic lookups and aggregate records — it is not 581,022
individual animal sightings. `validate_pack.py` reconciles per-source counts
across the normalization report, normalized CSV and SQLite, and writes
`reports/source_artifacts.json` with SHA-256 hashes, acquisition method and
permission status for every raw publisher file. Reproduce the
pipeline with:

```bash
python reference_data/bootstrap_reference_data.py --max-rows-per-source 50000

# Optional bounded NBN Atlas adapter for one project location:
python reference_data/bootstrap_reference_data.py \
    --nbn-lat <project-lat> --nbn-lon <project-lon> \
    --nbn-radius-km 5 --nbn-max-records 3000 --accept-nbn-terms
```

For Docker, run the same script against the persistent `/data` volume:

```bash
docker compose run --rm --build backend \
    python reference_data/bootstrap_reference_data.py \
    --nbn-lat <project-lat> --nbn-lon <project-lon> \
    --nbn-max-records 3000 --accept-nbn-terms
```

- Four EA "TAXA" archives contain millions of rows (macroinvertebrates alone
  had 7.9 M). `--max-rows-per-source` keeps a uniform random sample
  (reservoir sampling, fixed seed) so the reference DB stays usable; the
  normalization report records `source_rows_seen`/`rows_capped` per source.
  Raise the cap or pass `--full` where disk allows.
- `enrich_normalized.py` (run automatically by `normalize_sources.py`)
  performs the documented source-specific joins the generic mapper cannot:
  Biosys `TAXON_LIST_ITEM_KEY` → taxon names, INV `SITE_ID`/`SAMPLE_ID` →
  coordinates/dates, EA `*_RANKED_EASTING/NORTHING` + `SITE_FULL_*` →
  WGS84, UKPoMS `x1km_square` → 1 km-grid centroids. It only fills empty
  fields and never alters `raw_properties_json`.
- `ukbms_butterfly_occurrence_records` is the GBIF-mediated UKBMS
  occurrence archive (~10.2 M source rows, sampled to 50,000) fetched with
  `download_gbif_dataset.py`; UKBMS 2024 site locations and site indices are
  imported as well. BTO WeBS public annual summaries (OGL peak counts,
  indices and trends) are fetched by `download_webs_annual_peaks.py`;
  the BTO Bird Atlas (CC BY-NC 4.0, permission pending) and a registered
  ARG UK Record Pool CSV export (CC BY-NC record-level, permission pending)
  are imported; detailed WeBS and BTO raw schemes remain account/request-gated.
  Dormice and water voles are covered by the PTES datasets' public GBIF
  occurrence copies (`gbif_ptes_ndd_public`, `gbif_ptes_nwvmp_public`,
  CC BY-NC 4.0) plus the NRW NPAP redacted surveys (CC BY 4.0, Wales only)
  and the Natural England East Anglia water vole risk-zone layer
  (non-commercial licence, modelled zones — not observations). The full
  PTES NDMP monitoring database and authorised site-level water vole
  exports remain provider-gated; detailed BTO records are optional.
- Generated artifacts (`raw/`, large `normalized/` outputs, the SQLite DB,
  `reports/`) are git-ignored and docker-ignored. A fresh Docker volume
  therefore starts with only the packaged preview until
  `bootstrap_reference_data.py` (or the manual download/normalize/import
  commands) populates `/data/reference_data`.
- `POST /biodiversity/import` reruns normalize + import for an existing data
  dir; `POST /biodiversity/import?normalize=false` rebuilds only the SQLite
  DB from the current normalized CSV.
- Live NBN Atlas search (`POST /biodiversity/nbn/search`) is enabled by
  default in docker-compose (`FIELDPROOF_NBN_ENABLED:-1`); results are
  bounded, read-only and never persisted.

`normalized/reference_records_preview.csv` contains exactly four source rows shown in the public National Data Library preview for the National Woodland Bat Survey. They are verified **activity index metrics** for a delocalised NFI square, not individual bat sightings. The normalized point coordinate is the bounding-box centroid and carries a conservative half-diagonal uncertainty; the projected source polygon and original coordinates are preserved. The preview shows a 10-day survey interval, 27 monitoring point-nights and species-level/genus-level activity rows for Myotis, Nyctalus noctula, Pipistrellus pipistrellus and Pipistrellus pygmaeus. Only four preview rows are included; the full CSV is not bundled in this repository snapshot.

## Import-ready formats

The package exposes a canonical CSV, typed JSON Lines, JSON Schema and SQLite database. Run the normalizer followed by `python reference_data/import_into_sqlite.py`. The SQLite database has `external_reference_datasets` and `external_reference_records` tables and is intentionally separate from FieldProof's project survey evidence tables.

## Running it

See `reference_data/README.md` for exact download and normalisation commands. The download manager saves originals and SHA-256 hashes. It only downloads sources explicitly marked for public download. It does not bypass NBN login, ARG registration, BTO data requests, PTES account restrictions or record-specific licensing.

## Current sources and limitations

- National Woodland Bat Survey 2021-2024: OGL; activity indices on a delocalised NFI grid, not individual locations.
- Natural England great crested newt DLL eDNA/HSI 2017-2019: OGL; historical pond survey data.
- Natural England GCN Class Survey Licence Returns: OGL; presence-only, points are OS grid centroids.
- Environment Agency fish and Biosys macroinvertebrate archives: OGL; large tables that must be joined using source documentation.
- UK Pollinator Monitoring Scheme pan-trap/FIT data 2017-2023: OGL; required UK PoMS attribution.
- Environment Agency Otter Surveys 1977-2010: OGL; historical survey results only.
- Natural England wild-beaver catchment status 2025: OGL; catchment-level status rather than sightings.
- UKBMS butterfly occurrence dataset: CC BY 4.0 with specific attribution; sensitive site data may be excluded/generalised.
- NBN Atlas: broad multi-taxon occurrence search; record-level licences vary and some downloads require account/terms acceptance.
- BTO WeBS: open aggregate annual site peaks/site totals; detailed monthly/site records require a data request and may be chargeable.
- ARG UK Record Pool: registered-account CSV export under CC BY-NC record-level terms; commercial reuse needs provider permission.
- PTES dormice/water voles: public GBIF occurrence copies imported (CC BY-NC 4.0, non-commercial only); full NDMP monitoring data and authorised site exports still require PTES permission.

## Important safety and scientific limits

1. No records in a database does not mean the species is absent.
2. A nearby historical occurrence does not prove presence at the project site or date.
3. Presence-only datasets cannot support absence claims.
4. Spatially generalised or sensitive records must not be reverse-geocoded or made more precise.
5. Survey metrics such as acoustic activity indices are not counts of individual animals.
6. Do not combine data from different survey methods as if they were comparable measurements.
7. Apply the dataset licence and attribution on every use; records with non-commercial terms must not be used commercially.
8. New taxa and survey methods need their own professionally reviewed rules before FieldProof may audit those survey reports.

## Application integration (implemented)

The `fieldproof.biodiversity` package exposes the pack to the running app:

- `fieldproof/biodiversity/db.py` — paths, packaged-pack seeding into
  `FIELDPROOF_REFERENCE_DATA_DIR` and read-only connections to
  `FIELDPROOF_REFERENCE_DB` (falls back to the packaged starter DB).
- `repository.py` / `spatial.py` — filtered record queries with bounding-box
  prefilter + haversine confirmation, licence classification and
  project/run links (`external_reference_links`).
- `nbn_client.py` — opt-in live NBN Atlas lookup
  (`FIELDPROOF_NBN_ENABLED=1`), bounded by `FIELDPROOF_NBN_TIMEOUT_SECONDS`
  and `FIELDPROOF_NBN_MAX_RECORDS_PER_QUERY`; results are never persisted.
- `import_service.py` — runs `normalize_sources.py` +
  `import_into_sqlite.py` against the data dir (`POST /biodiversity/import`;
  `?normalize=false` rebuilds only the SQLite DB from the existing CSV).
- `service.py` — audit-run snapshot (`meta/external_reference_context`)
  capturing dataset versions (DB sha256), filters, spatial/temporal scope and
  `external_context_ids`; rendered as a report section in Markdown and PDF.
- `fieldproof/tools.py::query_reference_records` — read-only agent tool
  (integrity + claim_auditor agents), scoped to the project centre.

API: `GET /biodiversity/status|datasets|records|records/{id}|links`,
`POST /biodiversity/links|nbn/search|import`,
`GET /biodiversity/export.csv`, `GET /runs/{id}/external-context`.
Permissions: `biodiversity.read|query|link|export` (RBAC in
`fieldproof/auth/permissions.py`); import requires `projects.manage`.
Frontend: `/biodiversity` page (datasets, search, live NBN, links, export).
