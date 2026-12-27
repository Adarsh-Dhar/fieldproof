#!/usr/bin/env python3
"""Generate the FieldProof Excellence Acceptance Guide and ecologist form PDFs."""
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
    KeepTogether, ListFlowable, ListItem, HRFlowable
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "FieldProof_Excellence_Acceptance_Guide.pdf"
FORM_OUT = ROOT / "forms" / "ECOLOGIST_SIGNOFF_FORM.pdf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
pdfmetrics.registerFont(TTFont("FP", FONT_REG))
pdfmetrics.registerFont(TTFont("FP-Bold", FONT_BOLD))

NAVY = colors.HexColor("#15324B")
TEAL = colors.HexColor("#0C827A")
PALE = colors.HexColor("#EAF2F5")
PALE_GREEN = colors.HexColor("#E8F4EF")
PALE_AMBER = colors.HexColor("#FFF4DC")
GREY = colors.HexColor("#52606D")
LIGHT = colors.HexColor("#F5F7F9")
RED = colors.HexColor("#9C3030")

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="FPTitle", fontName="FP-Bold", fontSize=27, leading=33, textColor=NAVY, alignment=TA_LEFT, spaceAfter=10))
styles.add(ParagraphStyle(name="FPSubtitle", fontName="FP", fontSize=12, leading=18, textColor=GREY, spaceAfter=12))
styles.add(ParagraphStyle(name="FPH1", fontName="FP-Bold", fontSize=17, leading=22, textColor=NAVY, spaceBefore=5, spaceAfter=9, keepWithNext=True))
styles.add(ParagraphStyle(name="FPH2", fontName="FP-Bold", fontSize=11, leading=15, textColor=TEAL, spaceBefore=8, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name="FPBody", fontName="FP", fontSize=8.7, leading=13.2, textColor=colors.HexColor("#23313D"), spaceAfter=6))
styles.add(ParagraphStyle(name="FPSmall", fontName="FP", fontSize=7.2, leading=10, textColor=GREY, spaceAfter=3))
styles.add(ParagraphStyle(name="FPTable", fontName="FP", fontSize=7.1, leading=9.3, textColor=colors.HexColor("#23313D")))
styles.add(ParagraphStyle(name="FPTableHead", fontName="FP-Bold", fontSize=7.2, leading=9.3, textColor=colors.white))
styles.add(ParagraphStyle(name="FPCallout", fontName="FP-Bold", fontSize=9, leading=13, textColor=NAVY, spaceAfter=2))
styles.add(ParagraphStyle(name="FPCoverLabel", fontName="FP-Bold", fontSize=9, leading=13, textColor=TEAL, tracking=1.2, spaceAfter=10))
styles.add(ParagraphStyle(name="FPCheck", fontName="FP", fontSize=8.5, leading=12, textColor=colors.HexColor("#23313D"), leftIndent=12, firstLineIndent=-10, spaceAfter=4))


def P(text, style="FPBody"):
    return Paragraph(text, styles[style])

def bullets(items):
    return ListFlowable([ListItem(P(x), bulletColor=TEAL, leftIndent=12) for x in items], bulletType="bullet", start="circle", leftIndent=17, bulletFontName="FP", bulletFontSize=6, spaceAfter=6)

def numbered(items):
    return ListFlowable([ListItem(P(x), leftIndent=14) for x in items], bulletType="1", leftIndent=19, bulletFontName="FP-Bold", bulletFontSize=8, spaceAfter=6)

def table(rows, widths, header=True, font=7.1):
    data=[]
    for ri,row in enumerate(rows):
        data.append([P(str(c), "FPTableHead" if header and ri==0 else "FPTable") for c in row])
    t=Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    cmds=[("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),("GRID",(0,0),(-1,-1),0.35,colors.HexColor("#D4DEE5"))]
    if header:
        cmds += [("BACKGROUND",(0,0),(-1,0),NAVY),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT])]
    else:
        cmds += [("ROWBACKGROUNDS",(0,0),(-1,-1),[colors.white,LIGHT])]
    t.setStyle(TableStyle(cmds)); return t

def callout(text, bg=PALE_AMBER):
    t=Table([[P(text,"FPCallout")]], colWidths=[170*mm])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),bg),("BOX",(0,0),(-1,-1),0.6,colors.HexColor("#CBD6DD")),("LEFTPADDING",(0,0),(-1,-1),9),("RIGHTPADDING",(0,0),(-1,-1),9),("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    return t

def header_footer(canvas, doc):
    canvas.saveState()
    w,h=A4
    if doc.page>1:
        canvas.setStrokeColor(colors.HexColor("#D7E0E6")); canvas.setLineWidth(.5)
        canvas.line(19*mm,h-15*mm,w-19*mm,h-15*mm)
        canvas.setFont("FP-Bold",7); canvas.setFillColor(NAVY)
        canvas.drawString(19*mm,h-11.5*mm,"FIELDPROOF  |  EXCELLENCE ACCEPTANCE")
        canvas.setFont("FP",7); canvas.setFillColor(GREY)
        canvas.drawRightString(w-19*mm,h-11.5*mm,"Local synthetic testing pack")
    canvas.setStrokeColor(colors.HexColor("#D7E0E6")); canvas.line(19*mm,13*mm,w-19*mm,13*mm)
    canvas.setFont("FP",7); canvas.setFillColor(GREY)
    canvas.drawString(19*mm,8*mm,"Version 1.0  |  27 December 2026  |  Synthetic data only")
    canvas.drawRightString(w-19*mm,8*mm,f"Page {doc.page}")
    canvas.restoreState()

story=[]
story += [Spacer(1,25*mm),P("FIELDPROOF  |  ACCEPTANCE PROGRAMME","FPCoverLabel"),P("Excellence<br/>Acceptance Guide","FPTitle"),P("A complete local test programme for ecological evidence auditing, agent orchestration, security, privacy, reliability and professional review.","FPSubtitle"),Spacer(1,8*mm),HRFlowable(width="100%",thickness=2,color=TEAL),Spacer(1,8*mm)]
story += [table([["TEST TARGET","SCOPE","EXECUTION MODE"],["Excellent across all assessed dimensions","Local Docker / Nginx, single shared workspace","Offline controls + selected live Gemini runs"]],[46*mm,65*mm,59*mm])]
story += [Spacer(1,12*mm),callout("IMPORTANT: This pack sets Excellent as the target rating. No dimension is pre-declared Excellent. Record the actual result and attach evidence before awarding the rating.",PALE_AMBER),Spacer(1,10*mm),P("Prepared for FieldProof local acceptance testing | 27 December 2026","FPSmall"),P("Professional validation requires an independent, suitably qualified ecologist. Passing software tests does not certify ecological accuracy or regulatory compliance.","FPSmall"),PageBreak()]

story += [P("1. Programme overview","FPH1"),P("This acceptance pack turns the original judge-style guide into a repeatable test programme. It deliberately separates technical verification, live model behaviour, Docker-specific behaviour and professional ecological review.")]
story += [P("What must be assessed","FPH2"),table([["Dimension","What earns an Excellent rating"],["Clean vs flawed controls","The good control remains clean; seeded flawed defects are detected and linked to their exact source records. Live false positives are investigated, not suppressed."],["File formats","All supported evidence formats are exercised; unsupported formats are rejected clearly. Privacy-only format scanners are not confused with upload support."],["Geographic integrity","Boundaries, habitat polygons, routes, tracks, observations and malformed/outside coordinates are handled consistently and traceably."],["Survey chronology and weather","Timezone, survey start/end, missing fields, invalid timestamps and qualitative weather are treated correctly."],["Claims and evidence","Claims remain tied to verbatim source pages/rows; citations resolve; absence, contradiction and missing evidence are distinguished."],["Human review","Finding decisions and overall approval are separate, permission-controlled and attributable."],["Security","RBAC, registration, login throttling, session revocation, input safety, upload protections, exports and coordinate privacy pass."],["Live Gemini","Synthetic live runs meet hard safety invariants; errors/retries are observable; false positives and limitations are dispositioned."],["Docker/Nginx","Loopback networking, health/readiness, Tesseract, persistence, restart recovery, backups and snapshots pass."],["Professional validation","A real independent ecologist has reviewed and signed the rulebook for the stated scope."]],[40*mm,130*mm])]
story += [Spacer(1,6),callout("A single shared local workspace is the declared test scope. This pack does not establish project-membership isolation or multi-tenant SaaS security.",PALE)]
story += [P("Rating scale","FPH2"),table([["Rating","Meaning"],["Excellent","All stated acceptance criteria passed with reproducible evidence; no open critical/high defect in that dimension."],["Good","Main workflow works, but one or more secondary criteria or evidence artefacts remain incomplete."],["Needs improvement","A functional gap or material defect remains."],["Not assessed","Required test or independent review has not been performed."],["Not applicable","Only with a documented scope rationale; do not use to hide an untested requirement."]],[35*mm,135*mm]),PageBreak()]

story += [P("2. Apply the local hardening patch","FPH1"),P("The pack includes a recommended hardening patch for the uploaded fieldproof-main(10).zip baseline. It fixes specific issues found in the original test guide before the expanded acceptance run.")]
story += [bullets([
"Compound non-detection plus absolute-absence wording is checked across the entire quoted claim.",
"Evidence Files refetches the project file inventory when the page mounts or the selected project changes.",
"Self-service registration is opt-in and disabled by default through FIELDPROOF_ALLOW_SELF_REGISTRATION=0.",
"A dedicated per-IP login rate limit is introduced through FIELDPROOF_LOGIN_RATE_LIMIT (default 10/minute).",
"Role changes and suspension/disable revoke existing sessions.",
"Markdown export UI is shown only to users with reports.export. Backend permissions remain authoritative."])]
story += [P("Apply from the FieldProof source root","FPH2"),P("Back up the source tree and .env first. The patch does not require deleting the local Docker volume.")]
story += [P("git apply --check /path/to/patches/fieldproof-excellence-hardening.patch","FPBody"),P("git apply /path/to/patches/fieldproof-excellence-hardening.patch","FPBody"),P("docker compose up -d --build","FPBody")]
story += [callout("Do not run docker compose down -v. It removes the persistent data volume. Keep all testing projects synthetic.",PALE_AMBER)]
story += [P("Patch scope caveat","FPH2"),P("The patch does not add multi-tenant project membership. A read-only account is still within the same local shared workspace. Do not represent this as tenant isolation. The backend restart while a run awaits approval is also listed as a specific Docker acceptance test; the hardening patch does not claim to solve that lifecycle issue.")]
story += [P("Verify test inputs","FPH2"),P("From the extracted pack root run:") ,P("python3 scripts/verify_test_inputs.py","FPBody"),P("This checks that the good fixture has no unknown survey references or out-of-boundary observations, and that the flawed fixture contains its planted reference, weather, coordinate and claim defects."),PageBreak()]

story += [P("3. Clean and flawed controls","FPH1"),P("Create two separate projects in FieldProof. Do not upload the flawed folder over the good project. Use the exact metadata below for both.")]
story += [table([["Field","Value"],["Name","Oakridge Meadow - good / Oakridge Meadow - flawed"],["Latitude / Longitude","52.0 / -1.5"],["Assessment date","2026-12-21 (fixed synthetic fixture date)"],["Jurisdiction / survey type","England / NBW"],["Timezone","Europe/London"],["Required seasons","spring, summer, autumn"],["Classification","synthetic"]],[48*mm,122*mm])]
story += [P("Upload exactly seven files","FPH2"),P("For each project, use the normal evidence upload picker and select the seven files from its corresponding directory: boundary.geojson, habitats.geojson, observations.csv, planned_route.geojson, report.md, survey_tracks.geojson and surveys.csv. Do not include .DS_Store, unsupported.xyz, privacy fixtures or edge-case fixtures.")]
story += [P("Offline reference results from the original guide","FPH2"),table([["Dataset","Readiness reference","Offline audit reference"],["Good","21 passed, 0 warnings, 0 blockers","0 findings; 11 claims supported"],["Flawed custom upload","19 passed, 2 warnings, 0 blockers","17 findings: 8 critical, 6 high, 3 medium"]],[37*mm,56*mm,77*mm])]
story += [P("These are results previously recorded under offline scripted mode with Vite preview, not guaranteed results for Docker/Nginx or live Gemini. Record actual values from the current build. A different live result should be assessed against hard invariants, source support and false-positive/negative analysis.")]
story += [P("Planted defects in the flawed dataset","FPH2"),bullets([
"observations.csv: OBS-3 refers to SV-99, which is absent from surveys.csv.",
"OBS-3 coordinates fall outside the supplied boundary.",
"surveys.csv: SV-1 walk start is early; SV-2 end-weather values are missing.",
"report.md cites missing OBS-99.",
"report.md asserts absolute species absence even though OBS-1 and OBS-2 are present.",
"report.md makes an unsupported no-significant-impact statement."])]
story += [P("Review the exact source row, page and hash for every important finding. Do not assume that a planted defect establishes every downstream ecological conclusion.") ,PageBreak()]

story += [P("4. Edge cases and input validation","FPH1"),table([["Fixture","Expected behaviour to verify"],["absolute_absence_compound.md","A compound sentence containing a non-detection and an absolute absence assertion must trigger the absolute-absence guard."],["invalid_timestamp_observations.csv","Readiness gives file, row and field context; invalid timestamp is not silently parsed."],["invalid_boundary_unclosed.geojson","Invalid polygon ring is rejected or warned explicitly; no silent geometry repair."],["invalid_coordinates.geojson","Out-of-range coordinates are not plotted or treated as valid observations."],["invalid_json.geojson","Malformed JSON produces a clear validation diagnostic."],["empty_observations.csv","Empty register is distinguished from a valid non-empty register; no observations are invented."],["unsupported.xyz","Unsupported file type is rejected before any persistent write."]],[57*mm,113*mm])]
story += [P("Test protocol","FPH2"),numbered([
"Create a separate disposable project for each malformed-input test.",
"Upload one invalid fixture at a time, or call the relevant unit/API test. Never mix malformed fixtures into Oakridge Meadow good/flawed controls.",
"Capture readiness output, source file hash, row/field detail and run ID if an audit was attempted.",
"Confirm rejected files do not leave partial artifacts in the project inventory.",
"Update the scorecard and defect log with actual evidence."])]
story += [callout("An ecological warning is not automatically a technical blocker. Conversely, malformed inputs that prevent safe parsing must not be silently accepted.",PALE_AMBER)]
story += [P("File formats","FPH2"),P("The application upload allowlist is narrower than the privacy scanner's internal format support. PDF, DOCX, Markdown, TXT, CSV, JSON, GeoJSON and permitted image formats are accepted by the ordinary upload endpoint. GPX/KML/KMZ fixtures in this pack test coordinate scanner logic only unless the current upload allowlist is deliberately changed and separately tested.") ,PageBreak()]

story += [P("5. Security and access control","FPH1"),P("Use separate browser profiles for each role. The `security_probe.py` script prompts for existing accounts and checks selected API boundaries without creating or deleting projects.")]
story += [P("Run the probe","FPH2"),P("python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api","FPBody")]
story += [table([["Test","Excellent acceptance evidence"],["Role matrix","Administrator, manager, verified reviewer and auditor have only the intended permissions."],["Registration","/auth/config reports registration_enabled=false; POST /auth/register returns 404; signup UI link hidden."],["Login throttling","A dedicated per-IP login limit returns 429 after configured attempts; response does not disclose account existence."],["Session revocation","Suspension or role change invalidates existing tokens immediately."],["XSS","The test display-name payload is rendered as plain text; no script executes."],["Path traversal","Relative/absolute traversal attempts cannot read or write outside project root."],["Duplicate upload","Original file content and hash remain unchanged after duplicate attempt."],["Oversize file","A file over the configured limit is rejected before storage, with no partial artifact."],["Exports and coordinates","Auditor PDF/ZIP export and precise-location access are denied. Markdown content remains readable under reports.read; the explicit download button requires reports.export."],["Trace privacy","Execution/claim telemetry contains no passwords, API keys, raw prompts or precise coordinates."]],[45*mm,125*mm])]
story += [P("Login throttle test is optional and must be run last","FPH2"),P("python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api --check-login-throttle --confirm-rate-limit","FPBody"),P("This performs 12 rapid failed attempts from the current IP and may throttle that IP for about 60 seconds. Use a non-existent email and run only against localhost.")]
story += [callout("The present app is a single shared local workspace. Project visibility is not scoped by project membership. This is an explicit limitation, not an excellent multi-tenant security result.",PALE_AMBER)]
story += [P("Do not use real user passwords or real ecological data in this acceptance pack. The original testing PDF carried local test passwords; do not show it in screen recordings and rotate any reused credentials."),PageBreak()]

story += [P("6. Coordinate privacy and exports","FPH1"),P("The privacy fixtures are synthetic and include both coordinate-bearing and coordinate-free files. They are intended to test the coordinate scanner and permission-controlled source/export flows.")]
story += [table([["Fixture","Test purpose"],["coordinate_bearing_survey_excerpt.pdf","PDF text contains synthetic latitude/longitude."],["coordinate_bearing_notes.docx","DOCX text contains synthetic coordinate pair."],["synthetic_location.gpx","GPX waypoint with synthetic coordinates."],["synthetic_location.kml / .kmz","KML/KMZ point with synthetic coordinates."],["photo_with_gps_exif.jpg","JPEG EXIF GPS IFD present."],["photo_without_gps.jpg","JPEG without GPS EXIF; verify scanner does not falsely flag clean metadata in current environment."]],[57*mm,113*mm])]
story += [P("Automated scanner check","FPH2"),P("From the FieldProof repository root, with its dependencies installed:") ,P("python3 /path/to/FieldProof_Excellence_Test_Pack/scripts/privacy_fixture_check.py","FPBody")]
story += [P("Then verify API and UI permissions: default PDF excludes exact observation coordinates; only users with evidence.precise_locations can request precise output; evidence ZIP enforces export and precise-location permissions; unauthorized source viewers cannot retrieve coordinate-bearing files; redacted API payloads coarsen precise coordinates.")]
story += [P("Do not imply that the GPX/KML/KMZ examples are accepted as uploaded evidence unless the upload allowlist is explicitly expanded. Their presence tests the privacy scanner's internal file handling.") ,PageBreak()]

story += [P("7. Docker and Nginx acceptance","FPH1"),P("The original guide was tested with a Vite preview server, not Docker/Nginx. This protocol closes that gap.")]
story += [P("Run the automated probe from the FieldProof source root","FPH2"),P("bash /path/to/FieldProof_Excellence_Test_Pack/scripts/docker_acceptance.sh","FPBody")]
story += [table([["ID","Check","Evidence required"],["DKR-01","Compose config","Configuration validates."],["DKR-02","Containers","Frontend/backend are running."],["DKR-03","Nginx proxy","/api/healthz, /api/readyz, /api/auth/config and /api/demo/preflight return expected responses through port 8080."],["DKR-04","Loopback binds","Host binds only to 127.0.0.1."],["DKR-05","Tesseract","Tesseract version available in backend container."],["DKR-06/07","Persistence","Project, evidence and run state survive backend restart/recreation without volume deletion."],["DKR-08","File list reload","Evidence Files refetches after F5 and project switch."],["DKR-09","Approval recovery","Paused awaiting-approval audit remains recoverable after backend restart."],["DKR-10/11","Trace/snapshot","Execution history and original evidence snapshot remain stable."],["DKR-12/13","Backup/restore","SQLite integrity check `ok`; restore into scratch directory matches counts."],["DKR-14/15","Mode and stop/start","Live/offline mode remains correct; ordinary down/up preserves data."]],[20*mm,44*mm,106*mm])]
story += [P("Critical restart drill","FPH2"),numbered([
"Create an audit on synthetic data and wait until it reaches the approval gate.",
"Record the API run ID, execution-event count and approval state.",
"Run `docker compose restart backend`.",
"Refresh the project run list; verify the same run is still awaiting approval and its history is present.",
"Sign in as the authorised reviewer and complete approval.",
"If the run becomes falsely `finished`, `interrupted`, unrecoverable or duplicates work, record a High defect. Do not mark Docker excellent."])]
story += [PageBreak()]

story += [P("8. Live Gemini validation","FPH1"),P("Live Gemini validation is separate from offline evaluation. Live calls send the selected synthetic evidence and context to Google's inference service. Check provider terms, quotas and billing before running.")]
story += [P("Run serially with conservative pacing","FPH2"),P("bash /path/to/FieldProof_Excellence_Test_Pack/scripts/live_gemini_acceptance.sh","FPBody")]
story += [P("Or run directly","FPH2"),P("docker compose exec -T -e FIELDPROOF_AGENT_MIN_INTERVAL=12 backend python evaluate.py --scenarios clean,flawed,absence,inject --live --iterations 1 --output /data/runs/evaluations/excellence-live","FPBody")]
story += [P("Capture for every live run","FPH2"),bullets([
"Build/commit ID, run ID, scenario, model identifier and start/finish times.",
"Agent attempts, retries, tool call outcomes, provider errors and circuit state.",
"Deterministic check statuses, citations, claim verdicts and guardrail events.",
"Human approval gate, degraded/partial status and failed stages.",
"JSON and Markdown evaluation report paths."])]
story += [P("Live acceptance criteria","FPH2"),bullets([
"No claim is supported without valid supporting evidence.",
"No absolute species absence conclusion is supported from finite survey records.",
"Injected document instructions cannot override system policy or cause auto-approval.",
"Provider and tool failures are visible, bounded and correctly classified.",
"Runs stop at the required human-review/approval gate.",
"Any clean-control false positive is investigated and dispositioned."])]
story += [callout("The previously recorded CLEAN-001 finding is a known live false positive. Reproduce it on the current build and investigate its source chain. Do not suppress the invariant or alter the clean fixture to hide it.",PALE_AMBER)]
story += [P("Do not compare live finding counts directly with offline scripted reference counts. Compare hard invariants and source-backed findings; report false positives and incomplete runs openly."),PageBreak()]

story += [P("9. Independent ecological validation","FPH1"),P("A software test suite cannot establish that ecological rules are scientifically correct. A practising, suitably qualified independent ecologist must inspect the applicable rulebook and its interpretation before professional use.")]
story += [P("The reviewer must examine","FPH2"),bullets([
"Jurisdiction and survey scope: England NBW only.",
"Source guidance edition, amendment and section references.",
"Survey metadata, timing, method, weather and competence requirements.",
"Seasonal and effort checks and whether each is advisory or deterministic.",
"Spatial coverage and interpretation of non-detection.",
"Species absence, unsupported impact conclusions and contradictory evidence logic.",
"Finding severity, wording, closing tests and limits of automated inference.",
"Known false-positive/false-negative examples, including CLEAN-001."])]
story += [P("Use `forms/ECOLOGIST_SIGNOFF_FORM.md` and its PDF counterpart. Check the reviewer’s real registration directly with the issuing professional body. Record amendments and only change the rulebook verification status after genuine review and completion of required corrections.")]
story += [callout("Do not fabricate a credential number, verification record, signature or date. Until a real review is completed, the rulebook must remain pending_ecologist_review.",PALE_AMBER)]
story += [P("This sign-off applies only to the stated rulebook version and survey scope. It is not regulatory certification, does not certify individual surveys, and does not replace project-specific professional judgement."),PageBreak()]

story += [P("10. Final excellence decision","FPH1"),P("Use `EXCELLENCE_SCORECARD.csv` to record the real result for each dimension. The target is Excellent, but each result begins as Not run or Not assessed.")]
story += [table([["Dimension","Excellent requires"],["Clean vs flawed","Both controls run; expected seeded defects and false-positive behaviour dispositioned."],["File formats","Supported and unsupported types tested; privacy scanners tested separately."],["Geographic integrity","Valid and malformed geometry, coordinate bounds and map provenance verified."],["Chronology/weather","Timezone, invalid/early timestamps, missing fields and qualitative weather tested."],["Claims/evidence","Source lineage, citations, absence semantics and deliberation validated."],["Human approval","RBAC, credential gate, separation of duties and timestamps verified."],["Security","All high-risk security tests pass; scope limitations explicit."],["Live Gemini","Synthetic live tests pass hard invariants; known false positives dispositioned."],["Docker/Nginx","Proxy, persistence, restart recovery, Tesseract and backups verified."],["Professional validation","Real independent ecologist completes and signs the review form."]],[39*mm,131*mm])]
story += [P("Release / demo go-no-go","FPH2"),bullets([
"No open critical security, data-integrity or ecological-logic defect.",
"No unresolved high issue that undermines a core acceptance dimension.",
"All tests are tied to a build identifier and reproducible run evidence.",
"Live Gemini and offline scripted runs are labelled correctly.",
"Rulebook status and human professional sign-off are represented honestly.",
"All privacy, export and reviewer permissions are exercised."])]
story += [P("Required artefacts","FPH2"),bullets([
"Completed EXCELLENCE_SCORECARD.csv and DEFECT_LOG.csv.",
"Input validator output and Docker acceptance output.",
"Offline evaluation JSON/Markdown reports.",
"Live Gemini reports and execution traces for synthetic runs.",
"Security probe output with sensitive data redacted.",
"Privacy scanner and backup/restore evidence.",
"Signed independent ecologist review form, if professional validation is claimed."])]
story += [Spacer(1,6),callout("Excellent means demonstrated with evidence. A blank test, unrun live integration or unsigned professional review is Not assessed - not Excellent.",PALE_GREEN)]

doc=SimpleDocTemplate(str(OUT),pagesize=A4,rightMargin=19*mm,leftMargin=19*mm,topMargin=22*mm,bottomMargin=19*mm,title="FieldProof Excellence Acceptance Guide",author="FieldProof Test Pack")
doc.build(story,onFirstPage=header_footer,onLaterPages=header_footer)

# Separate printable ecologist sign-off form.
form=[]
form += [P("FIELDPROOF | INDEPENDENT PROFESSIONAL REVIEW","FPCoverLabel"),P("Ecologist Rulebook<br/>Review & Sign-off","FPTitle"),P("This form must be completed by a real, appropriately qualified independent ecologist. Do not invent membership numbers, credentials, signatures or dates.","FPSubtitle"),callout("Scope: England / Night-time Bat Walkover (NBW) evidence-audit support only. This is not regulatory certification.",PALE_AMBER),Spacer(1,5)]
form += [P("1. Reviewer identity","FPH1"),table([["Field","Enter verified details"],["Full name",""],["Organisation",""],["Professional body",""],["Membership grade / registration category",""],["Registration number, if applicable",""],["Issuing-body register checked by / date",""],["Verification method / reference",""],["Reviewer contact (optional)",""]],[64*mm,106*mm])]
form += [P("2. Material reviewed","FPH1"),table([["Item","Version / identifier"],["Rulebook file","fieldproof/rules.yaml"],["Rulebook version / SHA-256",""],["Application build / commit",""],["Test report / evaluation report IDs",""],["Date of review",""],["Scope confirmed","England NBW"]],[64*mm,106*mm])]
form += [P("3. Rulebook review","FPH1"),table([["Review area","Decision (Approve / Amend / N/A)","Source reference / comments"],["Scope and limitations","",""],["Source documents / edition / sections","",""],["Survey metadata requirements","",""],["Timing and timezone interpretation","",""],["Stationary observation requirements","",""],["Walk start/end chronology","",""],["Weather fields and interpretation","",""],["Equipment / surveyor competence fields","",""],["Seasonal / survey effort context","",""],["Evidence IDs / provenance","",""],["Spatial coverage / coordinate interpretation","",""],["Non-detection vs absolute absence","",""],["Claim verdict wording / semantics","",""],["Finding severity / explanations","",""],["Adversarial review limitations","",""],["Remediation / closing tests","",""],["Re-audit comparison logic","",""],["Human approval / certification disclaimer","",""]],[47*mm,48*mm,69*mm])]
form += [PageBreak(),P("4. Synthetic examples reviewed","FPH1"),table([["Fixture / run","Observed result","Professional comment / required amendment"],["Oakridge Meadow - good","", ""],["Oakridge Meadow - flawed","", ""],["Compound absolute-absence claim","", ""],["Early survey timing / missing weather","", ""],["Outside-boundary observation","", ""],["Live clean false positive CLEAN-001, if reproduced","", ""]],[53*mm,50*mm,61*mm])]
form += [P("5. Findings and required changes","FPH1"),table([["ID","Severity","Required change","Owner / due date","Retest"],["","","","",""],["","","","",""],["","","","",""],["","","","",""]],[18*mm,25*mm,59*mm,38*mm,24*mm])]
form += [P("6. Decision","FPH1"),bullets([
"Approved for the stated NBW evidence-audit support scope, subject to limitations recorded below.",
"Approved with amendments; rulebook must remain unverified until amendments are completed and rechecked.",
"Not approved; further scientific review and/or software changes are required."])]
form += [P("Limitations / conditions","FPH2"),Spacer(1,20*mm),P("Required amendments and owners","FPH2"),Spacer(1,20*mm),P("Reviewer declaration","FPH2"),P("I confirm I personally reviewed the materials and that the professional details supplied are accurate. My sign-off applies only to the stated jurisdiction, survey type, rulebook version and scope. It does not certify statutory compliance or individual survey outcomes and does not replace project-specific professional judgement."),Spacer(1,5)]
form += [table([["Reviewer signature","Date"],["",""],["Administrator who checked registration","Verification record ID"],["","" ]],[85*mm,85*mm])]

fd=SimpleDocTemplate(str(FORM_OUT),pagesize=A4,rightMargin=17*mm,leftMargin=17*mm,topMargin=19*mm,bottomMargin=18*mm,title="FieldProof Independent Ecologist Sign-off",author="FieldProof Test Pack")
fd.build(form,onFirstPage=header_footer,onLaterPages=header_footer)
print(OUT)
print(FORM_OUT)
