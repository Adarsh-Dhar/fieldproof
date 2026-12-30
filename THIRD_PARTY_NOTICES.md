# Third-party notices

FieldProof is built on open-source components and integrates optional
external services and public biodiversity datasets. This file summarises
the licensing posture; the authoritative dependency inventory is
generated from the lockfiles.

- **Full dependency disclosure:** `docs/THIRD_PARTY_NOTICES.md` lists the
  direct Python and JavaScript dependencies with declared versions and
  purposes, and explains how to regenerate the machine-readable
  `third_party_inventory.json`.
- **License verification:** lockfiles pin versions, but license terms
  must be verified per locked version before redistribution — see the
  "License and attribution verification" section of
  `docs/THIRD_PARTY_NOTICES.md`. Do not infer licenses for packages
  reporting unknown metadata.
- **Biodiversity reference data:** records from GBIF, NBN Atlas,
  Natural England, the Environment Agency, UKCEH, BTO, PTES, ARG UK and
  others carry per-record `licence`/`attribution` fields enforced by
  `fieldproof/biodiversity/licensing.py`. Permissive and
  attribution-required licences may be displayed/exported with
  attribution; `review_required` and `restricted` records are blocked
  from commercial-use paths. Raw third-party payloads are not
  redistributed in this repository or in backups — see
  `docs/DATA_SOURCES.md` and `reference_data/README.md`.
- **External services:** Google Gemini (live inference only — offline
  mode never calls it), Auth0 (optional SSO), S3-compatible storage
  (optional backups), OSM-compatible map tiles (optional basemap),
  GBIF/NBN APIs (optional reference lookups). See
  `docs/THIRD_PARTY_NOTICES.md` §"External services and data sources".
