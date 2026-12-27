# Third-party components and service disclosures

This file identifies the direct dependencies and external services declared by
the repository at the time of this source snapshot. The lockfiles are the
version authority. Transitive dependencies are not all enumerated below; use
the inventory script and lockfile before distributing a release.

## Python direct dependencies

| Component | Declared version | Purpose |
|---|---|---|
| `google-adk` | 2.17.1 | Agent and workflow orchestration |
| `shapely` | 2.2.0 | Geometry operations |
| `pyproj` | 3.8.0 | Coordinate reference transformations |
| `pandas` | 3.1.2 | Tabular evidence processing |
| `PyYAML` | 6.0.5 | Rulebook and configuration parsing |
| `PyMuPDF` (`pymupdf`) | 2.3 | PDF text/page extraction |
| `python-docx` | 1.2.0 | DOCX extraction |
| `fastapi` | 0.168.3 | HTTP API |
| `uvicorn` | 0.58.0 | ASGI server |
| `python-multipart` | 0.0.37 | Multipart evidence uploads |
| `pytest` | 9.2.0 | Automated tests |
| `reportlab` | >=4.2,<5 | PDF report generation |
| `argon2-cffi` | 25.1.0 | Password hashing |
| `PyJWT[crypto]` | 2.10.1 | Signed session token support |
| `python-dotenv` | 1.2.4 | Local environment configuration |
| `pytesseract` | 0.3.13 | Optional OCR integration |
| `Pillow` | >=10,<14 | Image processing |

## JavaScript direct dependencies

| Component | Declared version | Purpose |
|---|---|---|
| React / React DOM | ^18.3.1 | UI framework |
| React Router DOM | ^6.26.0 | Client-side routing |
| Leaflet | ^1.9.4 | Interactive maps |
| React Leaflet | ^4.2.1 | React map components |
| Lucide React | ^1.96.0 | Icons |
| Auth0 SPA SDK | ^2.32.0 | Optional OIDC SSO client |
| Vite | ^5.4.0 | Frontend build/dev server |
| TypeScript | ^5.5.4 | Type checking |
| Vitest | ^2.1.9 | Frontend tests |
| Testing Library | lockfile versions | Component tests |

## External services and data sources

- **Google Gemini / Google AI**: used for live model inference through the
  configured Google ADK model provider. Live mode sends required report/evidence
  context to the provider. Offline mode uses the local scripted `OfflineModel`
  and does not represent model inference.
- **GBIF**: optional supplementary taxonomic context. Disabled by default and
  enabled only when `FIELDPROOF_GBIF=1`. It is not used as definitive species
  identification evidence.
- **Auth0**: optional identity provider integration. Local password-based
  FieldProof accounts work without Auth0.
- **OpenStreetMap-compatible tile source**: Leaflet basemap tiles may be
  requested by the browser when a basemap is enabled. Evidence overlays and
  stored coordinates remain governed by FieldProof's location permissions.

## License and attribution verification

This document is a dependency disclosure, not a legal opinion or a substitute
for the license files distributed with each package. Verify the exact license
identifier and obligations for the locked versions before redistribution or
commercial use. In particular, review the licensing terms for PDF, OCR and
mapping components in the actual installed distributions and any system
packages included in the Docker image.

Generate a machine-readable inventory from the lockfiles and installed Python
environment:

```bash
python scripts/generate_dependency_inventory.py \
  --output third_party_inventory.json
```

The script reports all npm lockfile packages and installed Python distributions
with available license metadata. Missing metadata is reported as unknown; do
not infer or silently fill in a license. Review each package's included
`LICENSE` / `NOTICE` text and include required notices when distributing the
application or its bundled dependencies.

Docker system packages also need to be inventoried from the final image. The
backend image installs Debian's `tesseract-ocr`; the frontend image uses Nginx
and Node base images. Review the pinned image digests and their notices before
creating a redistributable release.
