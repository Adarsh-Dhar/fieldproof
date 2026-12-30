# Privacy and location-data handling

FieldProof processes ecological survey evidence that can contain personal
data (surveyor names, landowner contacts) and — critically — precise
species-location data. Precise bat roost locations are sensitive under
the BCT survey guidance and UK data-protection expectations; this
document describes how the system handles them.

## Sensitive location data

- `fieldproof/geo_privacy.py` implements coordinate protection:
  non-privileged viewers receive jittered or gridded coordinates; exact
  locations are only shown to roles holding the
  `evidence.precise_locations` permission.
- Raster image uploads are scanned for burned-in GPS/text coordinates
  (Tesseract OCR in `Dockerfile.backend`). If coordinates cannot be
  cleared, the image is **withheld** from callers lacking
  `evidence.precise_locations` — the check fails closed rather than
  leaking coordinates. Hosts without `tesseract-ocr` withhold all raster
  evidence from those callers (see `KNOWN_LIMITATIONS.md`).
- Spatial reference data may snap coordinates to reduced-precision
  grids (`spatial_resolution_m`, `grid_reference` fields in the
  biodiversity schema) per dataset policy.

## Access tiers

- RBAC roles (`fieldproof/auth/permissions.py`) gate every endpoint;
  the authorization matrix is enforced server-side and tested in
  `tests/test_authorization_matrix.py`.
- Workspace tenancy (`FIELDPROOF_ENFORCE_TENANCY=1`) restricts projects
  and runs to workspace members; with enforcement on, non-user
  identities (shared API key, anonymous dev identity) must hold explicit
  membership. See `ops/DEPLOY.md` "Workspaces".
- Suspended users and revoked sessions are denied on the next request.

## Personal data in accounts

- Passwords are Argon2-hashed; session tokens are signed with
  `FIELDPROOF_TOKEN_SECRET` and expire. Login endpoints are rate-limited
  per IP.
- With Auth0, FieldProof receives only the claims needed for identity
  (verified email, name); roles and professional credentials remain in
  the FieldProof database. See `ops/AUTH0.md`.
- `scripts/manage_user.py` prompts for passwords interactively — they
  are never echoed or stored in the repository.

## Data minimisation in backups and exports

- Backups encrypt at rest only when sent off-site (GPG AES256); local
  snapshots contain the same data as the live store and must be protected
  with the same care. Store backup passphrases in a secret manager, not
  in `.env` committed anywhere.
- PDF reports and API responses apply the same location-permission
  rules as the UI — exports do not bypass privacy tiers.
- Evaluation runs use synthetic fixtures only; do not point the
  evaluation harness at real client projects.

## Breach handling

Follow `SECURITY.md`: report privately, rotate `FIELDPROOF_API_KEY`,
`FIELDPROOF_TOKEN_SECRET`, backup passphrases and S3 credentials if
environment secrets may have been exposed, and review audit logs
(`ops/LOGGING.md`).
