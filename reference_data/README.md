# FieldProof — Real Biodiversity Reference Data Pack

## What this is

This is an integration-ready reference-data layer for England wildlife projects. It registers public biodiversity datasets and provides download/normalisation tools. It is deliberately separate from FieldProof's project `observations.csv` files: public historical/reference records are **not** first-hand observations collected for a particular development survey.

The pack includes a real four-row preview extracted from the National Woodland Bat Survey public CSV preview. It is clearly labelled as a partial preview, not the full bat dataset. Full publisher datasets can be fetched on the user's machine with the commands below.

## Included

- `sources.json` — 20 source definitions with direct URLs where public downloads exist, dataset periods, formats, licences, attribution and caveats.
- `normalized/reference_records_preview.csv` — common-schema sample rows from the official bat activity CSV preview. These are the only real data rows bundled in this starter pack; full raw publisher files are not bundled. Each row carries the publisher's grid-square geometry semantics; the derived centroid is accompanied by a conservative half-diagonal coordinate uncertainty and must not be treated as an animal location.
- `normalized/nwbs_bat_metrics_preview_source_rows.csv` — original source columns/values from those four preview rows.
- `schemas/external_reference_record.schema.json` — common reference record schema.
- `download_sources.py` — downloads open datasets into `raw/<source_id>/`, records byte counts and SHA-256 hashes.
- `download_nbn_occurrences.py` — location-bounded NBN Atlas occurrence search adapter (requires an explicit acceptance of NBN terms); its CSV is merged into the canonical table by the normalizer. `--scientific-name` (repeatable) and `--source-id` allow taxon-filtered pulls for dedicated sources such as `nbn_bird_occurrence_search`.
- `download_gbif_occurrences.py` — unauthenticated, paginated GBIF occurrence-search downloader for openly published dataset copies (e.g. the PTES National Dormouse Database and National Water Vole Monitoring Programme on GBIF, and the NRW NPAP water vole/otter surveys). Writes `normalized/<source_id>_occurrences.csv` plus raw JSONL and dataset metadata under `raw/<source_id>/`.
- `bootstrap_reference_data.py` — one-command fresh-deployment pipeline: open downloads → optional bounded NBN adapter → normalize → SQLite import → validation/report refresh.
- `normalize_sources.py` — flattens supported CSV/GeoJSON/ZIP/Darwin Core occurrence tables into a common CSV while preserving raw properties. Darwin Core `occurrence.txt` members are tab-delimited; XLSX members are read with optional `openpyxl`; legacy XLS members are read with optional `xlrd`; shapefile members are not parsed by this starter importer.
- `source_inventory.csv` — spreadsheet-friendly catalogue of all 20 registered sources.
- `reports/` — acquisition status, download, normalisation and validation reports.

## Get the open source files

Run from the FieldProof repository root. For a fresh deployment or a full rebuild, prefer the bootstrap pipeline:

```bash
# Download all open sources, normalize with the default 50,000-row/source cap,
# import into SQLite and refresh validation/acquisition reports.
python reference_data/bootstrap_reference_data.py --max-rows-per-source 50000

# Optional: add a bounded NBN Atlas occurrence search for one project location.
# This is location-specific contextual data, not a national bulk download.
python reference_data/bootstrap_reference_data.py \
  --nbn-lat <project-lat> --nbn-lon <project-lon> \
  --nbn-radius-km 5 --nbn-max-records 3000 --accept-nbn-terms
```

The same pipeline works inside the backend container against the persistent `/data` volume:

```bash
docker compose run --rm --build backend python reference_data/bootstrap_reference_data.py \
  --nbn-lat <project-lat> --nbn-lon <project-lon> \
  --nbn-max-records 3000 --accept-nbn-terms
```

For manual step-by-step operation:

```bash
# List the registered data sources and access requirements
python reference_data/download_sources.py --list

# Start with the most directly useful wildlife datasets
python reference_data/download_sources.py   --source national_woodland_bat_survey_2021_2024   --source natural_england_gcn_dll_edna_hsi_2017_2019   --source natural_england_gcn_class_survey_licence_returns   --source uk_poms_pan_trap_2017_2023   --source uk_poms_fit_counts_2017_2023   --source environment_agency_otter_surveys_1977_2010   --source natural_england_wild_beaver_catchments_2025   --source ukbms_butterfly_occurrence_records

# Optional: download the large Environment Agency freshwater/coastal archives
python reference_data/download_sources.py   --source environment_agency_freshwater_fish_counts   --source environment_agency_freshwater_fish_sites   --source environment_agency_freshwater_macroinvertebrates   --source environment_agency_biosys_taxon_info   --source environment_agency_trac_fish_counts   --source environment_agency_trac_benthic_invertebrates

# Normalise downloaded CSV/GeoJSON/Darwin Core occurrence tables into one external reference table
python -m pip install -r reference_data/requirements-optional.txt  # optional workbook readers
python reference_data/normalize_sources.py

# Import the normalized table and source catalogue into a local SQLite database
python reference_data/import_into_sqlite.py
```

Or fetch every source marked as openly downloadable (this can consume substantial bandwidth and disk):

```bash
python reference_data/download_sources.py --all-open
```

Downloaded originals are retained unchanged. Each download gets a SHA-256 hash in `reports/download_report.json`.

## NBN Atlas — local area occurrence records

NBN is the broad multi-taxon source. Search a radius around a real project location (radius options follow the provider documentation):

```bash
python reference_data/download_nbn_occurrences.py   --lat 52.0 --lon -1.5 --radius-km 5 --max-records 2000   --accept-nbn-terms
```

This example coordinate is only an example; replace it with the actual project location. The script uses the public occurrence-search endpoint, pageSize no more than 1,000, and preserves each returned record as raw JSON. Bulk CSV/TSV downloads from the NBN Atlas require login and acceptance of record-level licence terms. Do not use CC-BY-NC records in commercial products. Search results may not expose every field for every provider.

For sources requiring an account, request or data-sharing permission, put the permitted provider export under `raw/<source_id>/` (CSV, GeoJSON, ZIP, or supported spreadsheet), then rerun the normalizer. The normalizer will process supplied local files for those sources; it will not obtain restricted data itself.

## Import-ready outputs

After running the normalizer and SQLite importer, the package provides:

- `normalized/reference_records.csv` — canonical UTF-8 CSV.
- `normalized/reference_records.jsonl` — typed JSON Lines for API ingestion.
- `fieldproof_reference_data.sqlite` — source catalogue and record tables.
- `schemas/external_reference_record.schema.json` — JSON Schema contract.

The SQLite importer preserves raw source properties, licence/attribution, source record IDs, record coordinates/geometry semantics, retrieval dates, and preview flags.

## Commercial-use permission bookkeeping

`commercial_use_allowed` on an imported record is reserved for record-level or provider-issued permission. The dataset-level `commercial_use_allowed` flag in `sources.json` is stored separately as `dataset_commercial_use_allowed` and never satisfies a record grant by itself. A record-level flag only counts when `commercial_use_provenance` shows where it came from (`source_record`, `provider_record`, `adapter` or `record`).

Administrators can append provider permission decisions through `POST /biodiversity/permission-decisions` (permission `biodiversity.permissions.manage`) and inspect them with `GET /biodiversity/permission-decisions`. Decisions are stored in `FIELDPROOF_REFERENCE_DATA_DIR/permission_decisions.json`; the latest decision wins, `record_id: "*"` applies source-wide until superseded, and a newer source-wide `deny` revokes earlier record-level grants.

## Current FieldProof integration boundary

The current FieldProof application is still configured for England Night-time Bat Walkover (NBW) audits. This pack does **not** change that scope and does not insert external records into a bat project's `observations.csv`. Instead, it provides an `ExternalReferenceRecord` layer that should be connected to a future Biodiversity Intelligence feature or survey-module architecture.

Recommended future storage model:

- `external_reference_records` — each record from NBN or a named dataset, including provider, source ID, record date, taxon, geometry, record basis, verification, licence and attribution.
- `external_reference_datasets` — dataset title, provider, version, DOI/URL, licence, citation, checksum, retrieval date and limitations.
- `project_reference_links` — project-to-reference-record links and spatial/temporal relevance decisions.

Do not mix those records with project-collected observations. When using them in a report, label them as external contextual records and show the dataset date, spatial resolution and source.

## Access and licence categories

- `open_download`: direct source file is publicly downloadable subject to its licence.
- `open_download_with_attribution`: public file with required citation/attribution.
- `api_search_per_record_license_review`: location-bounded API search; review record-level licences.
- `open_summaries_plus_data_request_for_detail`: only aggregate summaries are openly downloadable; detailed rows require a request and may be chargeable.
- `free_account_required_for_download`: register and use the provider's export process.
- `controlled_monitor_access`: access limited to the monitoring site/participant or by provider agreement.

Some public data are historical or spatially generalised. A record is not a current site survey, and the absence of a record is not evidence of species absence.

## Main sources covered

The source registry includes bats; great crested newts; birds; amphibians/reptiles; mammals (including otters, beavers, dormice and water voles); freshwater and coastal fish; macroinvertebrates; pollinators; butterflies; and multi-taxon NBN occurrence searches.

A source being listed does not mean FieldProof has ecological rules for that survey type. New survey modules still require the correct survey protocol, deterministic checks, agent instructions, test fixtures and independent specialist review.


## Acquisition status in this delivered package

The package contains 20 registered source definitions (15 direct open-download sources and 5 sources that require a record-level licence review, an account, a request or controlled access). Four genuine rows from the National Woodland Bat Survey's public CSV preview are bundled as a sample. The full publisher binary archives have **not** been included in this package: the execution environment could not retrieve the publishers' binary download files. Run the local downloader from a computer with internet access to fetch them. The starter database therefore has four preview records and a complete source catalogue, not millions of imported wildlife observations.
