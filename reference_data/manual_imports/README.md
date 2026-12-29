# Manual / authorised imports

Some FieldProof reference sources cannot be fetched by `download_sources.py`
because they require a provider account, a data request, or written
permission. Place the original, unmodified files in the matching folder
under `../raw/`:

| Folder (`raw/…`)                 | Source                              | How to obtain |
|----------------------------------|-------------------------------------|---------------|
| `arg_uk_record_pool/`            | ARG UK Record Pool                  | Free registered account at recordpool.org.uk → CSV export (1 km; sensitive species stay at 10 km). Records are CC BY-NC — commercial reuse needs provider permission. Full-resolution access is limited to Local Recorders for their own areas. |
| `bto_webs_public_annual_summary/`| BTO WeBS annual summaries           | ~~Manual~~ Now automated: `python reference_data/download_webs_annual_peaks.py` pulls every species' annual peak counts from the WeBS Report Online (OGL); index/trend CSVs, metadata, summary report and methods PDF are in `raw/bto_webs_public_annual_summary/`. Site totals remain view-only. |
| `bto_webs_detailed_site_data/`   | BTO WeBS detailed counts            | BTO data request (chargeable for commercial use). |
| `bto_raw_survey_data_request/`   | BTO raw survey schemes              | BTO data request form. |
| `ptes_dormouse_ndmp/`            | PTES National Dormouse Monitoring   | Email ndmp@ptes.org for a licensed, non-identifying extract. |
| `ptes_dormouse_ndd/`             | PTES National Dormouse Database     | PTES dormouse data submission / ndmp@ptes.org. |
| `ptes_water_vole_monitoring/`    | PTES water vole site exports        | Monitor's own site CSV export, or watervoles@ptes.org for national extracts. |

Rules:

- Never modify the original export; normalisation is read-only.
- Keep the provider's licence/permission reference with the files.
- Do not include confidential site records as test fixtures.
