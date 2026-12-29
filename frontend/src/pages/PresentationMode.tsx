import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity, ArrowLeft, ArrowRight, BookOpen, CheckCircle2, Clipboard,
  Download, ExternalLink, FileText, MapPinned,
  Play, ShieldCheck, Sparkles, Users, Workflow, RefreshCw,
} from "lucide-react";
import {
  api, ApiError, type BuildInfo, type DemoPreflight, type ReadyInfo, type RunRef,
} from "../api/client";
import { loadDemoSession, type DemoSession } from "../api/demoUtils";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import Card from "../components/ui/Card";

interface ActiveDemo {
  session: DemoSession;
  runs: RunRef[];
}

interface StoryStep {
  id: string;
  title: string;
  time: string;
  purpose: string;
  narration: string;
  proof: string;
  section?: string;
}

const STORY: StoryStep[] = [
  {
    id: "scope",
    title: "Set the boundary",
    time: "0:00–0:40",
    purpose: "Explain what FieldProof does — and what it does not claim to do.",
    narration: "FieldProof audits whether an ecological survey report's claims are supported by the evidence submitted with it. It combines deterministic checks and specialised AI agents, while preserving the original evidence and requiring human review. It is an evidence-audit tool, not ecological certification or an automatic determination of species presence or absence.",
    proof: "Methodology scope, limitations and rulebook verification status are visible in the application and reports.",
  },
  {
    id: "readiness",
    title: "Inspect evidence readiness",
    time: "0:40–1:20",
    purpose: "Show how FieldProof identifies technical input issues before model execution.",
    narration: "Before spending model calls, FieldProof checks project metadata, report availability, survey records, weather, coordinates, references and spatial files. It reports Ready, Ready with warnings or Blocked, and binds warning acknowledgement to the current evidence manifest.",
    proof: "A readiness response, exact warning or blocker, correction guidance and evidence manifest hash.",
    section: "evidence/quality",
  },
  {
    id: "execution",
    title: "Watch the agents execute",
    time: "1:20–2:30",
    purpose: "Demonstrate actual orchestration, tools, retries and deterministic branches.",
    narration: "The audit begins with evidence ingestion and claim extraction. Four deterministic check branches run for coverage, timing, methodology and integrity. Specialist agents explain relevant results. The claim auditor assesses each extracted claim, the adversarial reviewer can challenge it, and the remediation planner proposes closing tests. The Execution Observatory records real agent attempts, tool calls, retries, handoffs and failures.",
    proof: "The run's persisted Execution Observatory events; clearly distinguish live Gemini execution from offline scripted execution.",
    section: "audit/summary",
  },
  {
    id: "claims",
    title: "Open claim deliberation",
    time: "2:30–3:25",
    purpose: "Show how a verdict is proposed, constrained and challenged.",
    narration: "For an individual claim, the interface preserves the auditor's original proposal, deterministic guardrail interventions, adversarial review and any later revision. A structured citation is distinguishable from a textual mention. Human disposition is recorded separately and does not rewrite the AI assessment.",
    proof: "A claim history, proposed and guarded verdicts, guardrail reason codes and source references.",
    section: "audit/claims",
  },
  {
    id: "map",
    title: "Make the geography inspectable",
    time: "3:25–4:05",
    purpose: "Connect observations and coverage concerns to the site.",
    narration: "The map shows the site boundary, habitats, planned route, recorded tracks, observations and review overlays. Selecting an object opens its recorded attributes and provenance. The map is based on the selected audit's evidence snapshot, not the mutable project folder.",
    proof: "Select one observation and one coverage finding; show source identifiers and the run-specific snapshot.",
    section: "evidence/map",
  },
  {
    id: "lineage",
    title: "Trace a result to its source",
    time: "4:05–4:45",
    purpose: "Prove that findings and claims can be followed back to original evidence.",
    narration: "The lineage explorer connects source files, report locations, observations, surveys, deterministic checks, verdicts, findings and human review events. Every relationship has a type. Model reasoning mentions are not presented as verified structured citations.",
    proof: "Open a source node and inspect the file hash, CSV row or document page, and related claim or finding.",
    section: "evidence/sources",
  },
  {
    id: "human",
    title: "Keep the ecologist in control",
    time: "4:45–5:30",
    purpose: "Demonstrate reviewer identity, disposition, evidence requests and approval.",
    narration: "The reviewer can confirm or dispute a finding, mark it not applicable with justification, request evidence and record remediation progress. These actions are auditable. A finding is not resolved just because a person says remediation is complete; the re-audit closing test determines resolution.",
    proof: "Show an authenticated review event and its timestamp, then distinguish it from the audit-level approval record.",
    section: "review/queue",
  },
  {
    id: "reaudit",
    title: "Compare the re-audit",
    time: "5:30–6:25",
    purpose: "Show how evidence changes and closing tests affect outcomes.",
    narration: "After corrected evidence is submitted, FieldProof recalculates readiness and creates a new evidence manifest. The comparison separates resolved, still-open, new, requires-review and unverified findings. The prior approved run remains the baseline.",
    proof: "Show changed file hashes, finding-level outcomes, remediation and the reviewer decision.",
    section: "review/comparison",
  },
  {
    id: "report",
    title: "Issue the audit record",
    time: "6:25–7:10",
    purpose: "Finish with a professional report and the evidence used for that run.",
    narration: "The report consolidates the project scope, limitations, claims, findings, source inventory, map, adversarial review, remediation, comparison and human decision. The evidence appendix contains the immutable files ingested for that audit and a hash manifest.",
    proof: "Download the PDF and evidence ZIP, then verify the archive manifest against the run snapshot.",
    section: "reports",
  },
  {
    id: "limits",
    title: "State the limits honestly",
    time: "7:10–7:45",
    purpose: "Close with the scope, evidence and validation boundaries.",
    narration: "The current rulebook scope is England night-time bat walkover surveys; other survey modules are unreviewed prototypes. Synthetic evaluation measures software invariants and fixture behaviour, not ecological accuracy. Live model results can vary. Qualified ecological review remains necessary before the rules or findings are relied upon professionally.",
    proof: "Show methodology status and the evaluation report, including failed invariants and known issues.",
  },
];

function statusTone(ok: boolean): "success" | "danger" {
  return ok ? "success" : "danger";
}

function formatRunStatus(run?: RunRef): string {
  if (!run) return "No audit run yet";
  return String(run.status ?? "unknown").replace(/_/g, " ");
}

function scriptText(project: string | null, mode: string): string {
  const header = `FieldProof — technical walkthrough\nProject: ${project ?? "Create a synthetic demo first"}\nMode: ${mode}\n`;
  return header + "\n" + STORY.map((step, index) =>
    `${index + 1}. ${step.time} — ${step.title}\nPurpose: ${step.purpose}\nNarration: ${step.narration}\nProof: ${step.proof}`,
  ).join("\n\n");
}

export default function PresentationMode() {
  const navigate = useNavigate();
  const [preflight, setPreflight] = useState<DemoPreflight | null>(null);
  const [ready, setReady] = useState<ReadyInfo | null>(null);
  const [buildInfo, setBuildInfo] = useState<BuildInfo | null>(null);
  const [activeDemo, setActiveDemo] = useState<ActiveDemo | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshedAt, setRefreshedAt] = useState("");
  const [stepIndex, setStepIndex] = useState(0);
  const [showNotes, setShowNotes] = useState(true);
  const [copyMessage, setCopyMessage] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    const results = await Promise.allSettled([
      api.demoPreflight(),
      api.readyz(),
      api.healthz(),
    ]);
    if (results[0].status === "fulfilled") setPreflight(results[0].value);
    else setError(results[0].reason instanceof ApiError
      ? results[0].reason.message : String(results[0].reason));
    if (results[1].status === "fulfilled") setReady(results[1].value);
    else setReady(null);
    if (results[2].status === "fulfilled") setBuildInfo(results[2].value.backend);
    else setBuildInfo(null);

    const session = loadDemoSession();
    if (session) {
      try {
        const meta = await api.projectMeta(session.project);
        if (meta?.fieldproof_demo === true &&
            meta?.data_classification === "synthetic") {
          const runs = await api.projectRuns(session.project);
          setActiveDemo({ session, runs });
        } else {
          setActiveDemo(null);
        }
      } catch {
        setActiveDemo(null);
      }
    } else {
      setActiveDemo(null);
    }
    setSessionChecked(true);
    setRefreshedAt(new Date().toLocaleTimeString());
    setLoading(false);
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const story = STORY[stepIndex];
  const latestRun = activeDemo && activeDemo.runs.length > 0
    ? activeDemo.runs[activeDemo.runs.length - 1]
    : undefined;
  const localHost = typeof window !== "undefined" &&
    ["localhost", "127.0.0.1", "::1"].includes(window.location.hostname);
  const modeLabel = !preflight
    ? "AI mode unavailable"
    : preflight.offline_fallback
      ? "Offline scripted mode"
      : "Live Gemini configured";
  const modeTone = !preflight ? "neutral" : preflight.offline_fallback ? "warning" : "success";
  const serviceReady = !!ready?.ready;
  const preflightReady = !!preflight?.ready;
  const currentBuild = ready?.backend ?? buildInfo;
  const activeProject = activeDemo?.session.project ?? null;

  const stepUrl = useCallback((section?: string) => {
    if (!activeProject || !section) return "";
    const base = `/projects/${encodeURIComponent(activeProject)}/${section}`;
    return latestRun?.api_run_id
      ? `${base}?run=${encodeURIComponent(latestRun.api_run_id)}`
      : base;
  }, [activeProject, latestRun?.api_run_id]);

  const stepsWithRoutes = useMemo(() => STORY.map((step, index) => ({
    ...step,
    index,
    href: stepUrl(step.section),
  })), [stepUrl]);

  async function copyScript() {
    const text = scriptText(activeProject, modeLabel);
    try {
      await navigator.clipboard.writeText(text);
      setCopyMessage("Presenter script copied.");
    } catch {
      setCopyMessage("Clipboard access is unavailable. Use Print / Save as PDF for the notes.");
    }
    window.setTimeout(() => setCopyMessage(""), 3500);
  }

  function downloadScript() {
    const text = scriptText(activeProject, modeLabel);
    const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "fieldproof-judge-walkthrough.md";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="judge-page">
      <div className="judge-header-actions">
        <div>
          <div className="judge-eyebrow">FIELDPROOF · TECHNICAL PRESENTATION</div>
          <h1>Judge walkthrough</h1>
          <p className="page-subtitle">
            A guided, evidence-first route through the local FieldProof build.
            All demo projects must be synthetic.
          </p>
        </div>
        <div className="judge-actions no-print">
          <Button variant="secondary" onClick={() => void refresh()} disabled={loading}>
            <RefreshCw size={15} /> {loading ? "Checking…" : "Refresh preflight"}
          </Button>
          <Button variant="ghost" onClick={() => window.print()}>
            <FileText size={15} /> Print notes
          </Button>
        </div>
      </div>

      <div className="judge-hero">
        <div className="judge-hero-copy">
          <div className="judge-hero-kicker"><span className="judge-live-dot" /> LOCAL-FIRST ECOLOGICAL EVIDENCE AUDIT</div>
          <h2>Make every ecological conclusion traceable to its evidence.</h2>
          <p>
            FieldProof combines deterministic checks, specialist AI agents,
            adversarial review and human approval to audit the evidence behind
            a survey report — without claiming to certify ecological compliance.
          </p>
          <div className="judge-hero-badges">
            <Badge tone={localHost ? "success" : "info"}>{localHost ? "Local environment" : "Hosted environment"}</Badge>
            <Badge tone={modeTone}>{modeLabel}</Badge>
            <Badge tone="neutral">Synthetic demo only</Badge>
          </div>
          <div className="judge-hero-cta no-print">
            <Button onClick={() => navigate("/demo")}>
              <Play size={15} /> {activeProject ? "Open guided demo" : "Create demo project"}
            </Button>
            {activeProject && latestRun?.api_run_id && (
              <Button variant="secondary" onClick={() => navigate(stepUrl("audit/summary"))}>
                Open latest audit <ExternalLink size={14}/>
              </Button>
            )}
          </div>
        </div>
        <div className="judge-hero-mark" aria-hidden="true">
          <div className="judge-mark-orbit orbit-one" />
          <div className="judge-mark-orbit orbit-two" />
          <div className="judge-mark-core"><span>FP</span><small>EVIDENCE</small></div>
          <div className="judge-mark-node node-one" />
          <div className="judge-mark-node node-two" />
          <div className="judge-mark-node node-three" />
        </div>
      </div>

      <div className="judge-status-grid" aria-label="Local system status">
        <div className="judge-status-card">
          <span className="judge-status-label">Backend readiness</span>
          <strong>{loading ? "Checking…" : serviceReady ? "Ready" : "Needs attention"}</strong>
          <span className="judge-status-meta">{currentBuild?.version ? `Version ${currentBuild.version}` : "Local API health probe"}</span>
          <Badge tone={loading ? "neutral" : statusTone(serviceReady)}>{loading ? "Checking" : serviceReady ? "Healthy" : "Not ready"}</Badge>
        </div>
        <div className="judge-status-card">
          <span className="judge-status-label">Demo preflight</span>
          <strong>{loading ? "Checking…" : preflightReady ? "Core checks ready" : "Issues found"}</strong>
          <span className="judge-status-meta">Storage, database, model configuration and demo prerequisites</span>
          <Badge tone={loading ? "neutral" : statusTone(preflightReady)}>{loading ? "Checking" : preflightReady ? "Ready" : "Review checks"}</Badge>
        </div>
        <div className="judge-status-card">
          <span className="judge-status-label">Active synthetic project</span>
          <strong>{activeProject ?? (sessionChecked ? "No active demo" : "Checking…")}</strong>
          <span className="judge-status-meta">{activeDemo ? `Scenario: ${activeDemo.session.scenario}` : "Create or restore a project in Guided demo"}</span>
          <Badge tone={activeDemo ? "success" : "neutral"}>{activeDemo ? "Verified synthetic marker" : "Not selected"}</Badge>
        </div>
        <div className="judge-status-card">
          <span className="judge-status-label">Latest audit</span>
          <strong>{formatRunStatus(latestRun)}</strong>
          <span className="judge-status-meta">{latestRun?.api_run_id ?? "No run recorded for this demo"}</span>
          <Badge tone={latestRun ? "info" : "neutral"}>{latestRun?.mode === "offline" ? "Scripted" : latestRun?.mode === "live" ? "Live" : "Awaiting run"}</Badge>
        </div>
      </div>

      {error && <div className="judge-inline-error" role="alert">{error}</div>}
      {ready && !ready.ready && (
        <div className="judge-inline-warning" role="status">
          The local backend is not fully ready. Review the readiness checks below before presenting a live run.
        </div>
      )}
      {preflight?.offline_fallback && (
        <div className="judge-inline-warning" role="status">
          Gemini is not configured. This installation can demonstrate offline scripted workflow behaviour, but it must not be described as live AI execution.
        </div>
      )}

      <div className="judge-main-grid">
        <div className="judge-main-column">
          <Card title="Technical walkthrough" actions={<Badge tone="accent">7–8 minutes</Badge>}>
            <div className="judge-story-layout">
              <ol className="judge-story-list">
                {stepsWithRoutes.map((step) => (
                  <li key={step.id} className={step.index === stepIndex ? "active" : ""}>
                    <button type="button" onClick={() => setStepIndex(step.index)} aria-current={step.index === stepIndex ? "step" : undefined}>
                      <span className="judge-story-number">{step.index + 1}</span>
                      <span className="judge-story-title">{step.title}<small>{step.time}</small></span>
                      {step.index === stepIndex && <span className="judge-story-current">Current</span>}
                    </button>
                  </li>
                ))}
              </ol>
              <div className="judge-story-detail" aria-live="polite">
                <div className="judge-story-detail-top">
                  <span>SCENE {String(stepIndex + 1).padStart(2, "0")} / {STORY.length}</span>
                  <span>{story.time}</span>
                </div>
                <h3>{story.title}</h3>
                <p className="judge-story-purpose">{story.purpose}</p>
                <div className="judge-proof-box">
                  <strong>Show this evidence</strong>
                  <p>{story.proof}</p>
                </div>
                <div className="judge-notes-toggle no-print">
                  <button type="button" className="link" onClick={() => setShowNotes((value) => !value)}>
                    <BookOpen size={14}/> {showNotes ? "Hide" : "Show"} speaker notes
                  </button>
                </div>
                {showNotes && <blockquote className="judge-narration">“{story.narration}”</blockquote>}
                <div className="judge-story-controls no-print">
                  <Button variant="secondary" size="sm" disabled={stepIndex === 0} onClick={() => setStepIndex((index) => Math.max(0, index - 1))}>
                    <ArrowLeft size={14}/> Previous
                  </Button>
                  {story.section && activeProject ? (
                    <Button size="sm" onClick={() => navigate(stepUrl(story.section))}>
                      Open workspace <ExternalLink size={13}/>
                    </Button>
                  ) : !activeProject ? (
                    <Button size="sm" onClick={() => navigate("/demo")}>Set up synthetic demo <ArrowRight size={14}/></Button>
                  ) : null}
                  <Button variant="secondary" size="sm" disabled={stepIndex === STORY.length - 1} onClick={() => setStepIndex((index) => Math.min(STORY.length - 1, index + 1))}>
                    Next <ArrowRight size={14}/>
                  </Button>
                </div>
              </div>
            </div>
          </Card>

          <Card title="System architecture">
            <div className="judge-architecture-flow" aria-label="FieldProof architecture flow">
              <div className="judge-architecture-node"><FileText/><strong>Evidence</strong><small>PDF · CSV · GeoJSON</small></div>
              <span className="judge-architecture-arrow">→</span>
              <div className="judge-architecture-node"><ShieldCheck/><strong>Deterministic checks</strong><small>4 parallel branches</small></div>
              <span className="judge-architecture-arrow">→</span>
              <div className="judge-architecture-node"><Workflow/><strong>8 specialist agents</strong><small>ADK orchestration</small></div>
              <span className="judge-architecture-arrow">→</span>
              <div className="judge-architecture-node"><Users/><strong>Human review</strong><small>Approval and re-audit</small></div>
            </div>
            <p className="judge-doc-hint">The detailed diagrams, agent responsibilities and setup notes are included as Markdown files in the project repository.</p>
          </Card>
        </div>

        <aside className="judge-side-column">
          <Card title="Preflight checks" actions={<button className="link" type="button" onClick={() => void refresh()} disabled={loading}>Refresh</button>}>
            {ready && (
              <div className="judge-check-group">
                <h4>Runtime</h4>
                {Object.entries(ready.checks ?? {}).map(([name, check]) => (
                  <div className="judge-check-row" key={`ready-${name}`}>
                    {check.ok ? <CheckCircle2 className="ok-icon" size={15}/> : <Activity className="bad-icon" size={15}/>}
                    <span>{name.replace(/_/g, " ")}</span>
                    <Badge tone={statusTone(check.ok)}>{check.ok ? "OK" : "Issue"}</Badge>
                  </div>
                ))}
              </div>
            )}
            {preflight && (
              <div className="judge-check-group">
                <h4>Demo requirements</h4>
                {Object.entries(preflight.checklist ?? {}).map(([name, check]) => (
                  <div className="judge-check-row" key={`demo-${name}`}>
                    {check.ok ? <CheckCircle2 className="ok-icon" size={15}/> : <Activity className="bad-icon" size={15}/>}
                    <span title={check.detail}>{name.replace(/_/g, " ")}</span>
                    <Badge tone={statusTone(check.ok)}>{check.ok ? "OK" : "Review"}</Badge>
                  </div>
                ))}
              </div>
            )}
            <p className="judge-last-refresh">{refreshedAt ? `Last checked ${refreshedAt}` : "Preflight has not completed"}</p>
          </Card>

          <Card title="Presenter resources">
            <div className="judge-resource-list">
              <button type="button" onClick={() => void copyScript()}><Clipboard size={15}/> Copy narration script</button>
              <button type="button" onClick={downloadScript}><Download size={15}/> Download run of show</button>
              <Link to="/demo"><Play size={15}/> Guided demo setup</Link>
              <Link to="/projects"><MapPinned size={15}/> Project directory</Link>
              <Link to="/"><Activity size={15}/> Audit command centre</Link>
            </div>
            {copyMessage && <p className="judge-copy-message" role="status">{copyMessage}</p>}
          </Card>

          <Card title="Evidence and limitations">
            <ul className="judge-limit-list">
              <li>Current rulebook scope: England night-time bat walkover surveys. Other modules are unreviewed prototypes.</li>
              <li>Offline mode tests workflow plumbing; it is not live model judgement.</li>
              <li>Evaluation invariants measure software behaviour on synthetic fixtures, not ecological accuracy.</li>
              <li>Human approval is required; findings are not compliance certification.</li>
              <li>Live model runs depend on provider availability and may vary.</li>
            </ul>
            <Link className="link" to="/settings">Review methodology and local configuration →</Link>
          </Card>
        </aside>
      </div>

      <footer className="judge-footer">
        <span><Sparkles size={14}/> FieldProof technical demonstration</span>
        <span>{currentBuild?.build_sha ? `Build ${currentBuild.build_sha.slice(0, 12)}` : "Build identifier unavailable"}</span>
        <span>{currentBuild?.build_time || "Local build"}</span>
      </footer>
    </section>
  );
}
