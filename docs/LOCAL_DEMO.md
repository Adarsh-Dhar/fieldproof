# FieldProof local demonstration guide

This guide runs the complete demonstration on one computer. It does not
require Render, Vercel, Auth0 or a public endpoint. Live Gemini mode still
uses Google's external inference service; Offline mode is local scripted
execution and must not be presented as live AI judgement.

## 1. Start the local stack

```bash
cp .env.example .env
# Set GOOGLE_API_KEY only if you plan to demonstrate Live Gemini mode.
docker compose up -d --build
```

Open `http://localhost:8080`. The Compose frontend is bound to
`127.0.0.1:8080`; the API is reached through Nginx at `/api` and is not
published on the host by default.

## 2. Sign in and verify roles

Use the local administrator, project-manager and reviewer accounts created
for this installation. Use a separate browser profile for each role because
sessions are held in browser storage. The person performing ecologist review
must have a genuinely verified credential; a QA account or seeded demo
identity must not be represented as a qualified professional.

## 3. Preflight

Check backend readiness before recording:

```bash
curl -fsS http://127.0.0.1:18000/readyz
```

Review the response for:

- Backend readiness and build identifier.
- Project/output storage and database health.
- Whether the Gemini key is present (otherwise Offline scripted mode is
  explicitly labelled).

A backend-ready status does not mean live model quota is available. For live
mode, confirm provider quota and network connectivity separately.

## 4. Create an isolated synthetic project

Run `./scripts/prepare_demo.sh` (or create a project through the normal
New Project flow and upload the synthetic fixtures). Demo projects are
server-marked synthetic and use a `demo_*` project identifier. Do not edit
packaged fixture files directly. Use the supported correction action for the
flawed-to-corrected walkthrough.

## 5. Recommended sequence

1. Evidence Files — show the report and source records.
2. Evidence Readiness — inspect a warning or blocker and manifest digest.
3. Audit Execution — run the audit; expand Agent Progress and Execution
   Observatory. State clearly whether the run is Live Gemini or Offline.
4. Claims & Challenges — open one claim's deliberation and lineage panel.
5. Evidence Map — select an observation and coverage review object.
6. Evidence Sources — follow a finding or claim to original source material.
7. Review Queue — record a reviewer disposition or evidence request using the
   correctly authorised reviewer account.
8. Approval — record the human decision separately from agent assessments.
9. Corrected evidence — for the flawed scenario, apply the synthetic correction
   pack and rerun readiness.
10. Re-audit and Comparison — compare with the reviewer-decided baseline.
11. Reports — download the PDF and evidence ZIP and inspect the ZIP manifest.

Work through the project workspace directly from the Projects page; the
sequence above maps one-to-one onto the Evidence, Audit, Review and Reports
sections of the selected project.

## 6. Preserve evidence of the demonstration

Keep the evaluation JSON and Markdown report, the run IDs used in the video,
the build identifier, and the final report/evidence ZIP. Do not present sample
metric values, an offline scripted run, or a fault-injection scenario as a
live model result.

## 7. Clean up

Use `./scripts/reset_demo.sh` (or the backend demo reset endpoint) to remove a
synthetic demo project. The reset endpoint refuses projects that do not carry
server-managed synthetic demo markers. Do not use `docker compose down -v`
unless you intentionally want to delete the persistent local database,
projects and run history.
