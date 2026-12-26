import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  api, ApiError, type DemoPreflight, type DemoScenario, type RunRef,
} from "../api/client";
import { useSelection } from "../api/selection";
import { useAuth } from "../context/AuthContext";
import {
  clearDemoSession, DEMO_STEPS, isStepComplete, loadDemoSession,
  markStepComplete, newDemoSession, saveDemoSession, updateSession,
  type DemoProgressContext, type DemoSession,
} from "../api/demoUtils";
import ScenarioCard from "../components/demo/ScenarioCard";
import DemoStepper, { type StepState } from "../components/demo/DemoStepper";
import type { DemoStep } from "../api/demoUtils";

export default function DemoMode() {
  const navigate = useNavigate();
  const { setProject, projects, projectsLoaded } = useSelection();
  const { can } = useAuth();
  const canManage = can("projects.manage");

  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [scenariosError, setScenariosError] = useState("");
  const [selected, setSelected] = useState("");
  const [session, setSession] = useState<DemoSession | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [ctx, setCtx] = useState<DemoProgressContext>({ projectExists: false });
  const [manifestSha, setManifestSha] = useState("");
  const [preflight, setPreflight] = useState<DemoPreflight | null>(null);
  const [resetting, setResetting] = useState(false);

  // Demo preflight — backend health, model config and writable storage.
  useEffect(() => {
    api.demoPreflight().then(setPreflight).catch(() => setPreflight(null));
  }, []);

  // Scenario catalogue — a static list; loading it never provisions anything.
  useEffect(() => {
    api.demoScenarios()
      .then((r) => setScenarios(r.scenarios))
      .catch((e) => setScenariosError(
        e instanceof ApiError ? e.message : String(e)));
  }, []);

  // Restore any persisted demo session.
  useEffect(() => {
    setSession(loadDemoSession());
  }, []);

  const persist = useCallback((s: DemoSession | null) => {
    setSession(s);
    if (s) saveDemoSession(s); else clearDemoSession();
  }, []);

  // Gather live progress context for the active demo project.
  const refreshProgress = useCallback(async (s: DemoSession) => {
    const next: DemoProgressContext = { projectExists: false };
    try {
      const meta = await api.projectMeta(s.project);
      next.projectExists = !!meta;
      next.correctionApplied = !!meta.demo_correction_applied;
      next.correctedAt = meta.demo_corrected_at ?? "";
    } catch {
      next.projectExists = false;
    }
    try {
      const r = await api.readiness(s.project);
      setManifestSha(r.manifest_sha256 ?? "");
      next.manifestSha256 = r.manifest_sha256 ?? "";
    } catch {
      setManifestSha("");
    }
    let runs: RunRef[] = [];
    try {
      runs = await api.projectRuns(s.project);
    } catch { /* project may be gone */ }
    next.runs = runs;
    const latest = runs[runs.length - 1];
    next.latestRunStatus = latest?.status;
    if (latest?.api_run_id && latest.api_run_id !== s.latestRunId) {
      persist(updateSession(s, { latestRunId: latest.api_run_id }));
    }
    // Runs created after the correction distinguish the re-audit from the
    // first audit of the flawed evidence.
    const afterCorrection = next.correctedAt
      ? runs.filter((run) =>
          !!run.created_at && run.created_at >= next.correctedAt!)
      : [];
    next.hasPostCorrectionRun = afterCorrection.some(
      (run) => run.status === "finished" ||
               run.status === "awaiting_approval");
    // The guided review happens on the FIRST audit, before any re-audit —
    // checking the latest run would lose that progress once a second run
    // exists. The baseline approval check uses the same first run.
    const firstRun = runs[0];
    let firstWorkbench: any = null;
    if (firstRun?.api_run_id) {
      try {
        firstWorkbench = await api.reviewWorkbench(firstRun.api_run_id);
        const wb = firstWorkbench;
        const hasFindingReview = wb.review_events.length > 0;
        const hasRequestActivity = wb.evidence_requests.some(
          (request: any) =>
            (request.events ?? []).some((event: any) =>
              ["created", "fulfilled"].includes(String(event.event))));
        const hasFinalDecision = ["approve", "reject"].includes(
          String(wb.approval?.decision ?? ""));
        next.hasReviewActivity =
          hasFindingReview || hasRequestActivity || hasFinalDecision;
        next.hasApprovedBaseline =
          wb.approval?.decision === "approve";
      } catch { /* run may have no review data yet */ }
    }
    if (latest?.api_run_id &&
        ["finished", "awaiting_approval"].includes(latest.status)) {
      // The report step completes only when the final run verifiably
      // produced a non-empty report — opening the page is not enough.
      try {
        const report = await api.report(latest.api_run_id);
        next.hasFinalReport =
          typeof report === "string" && report.trim().length > 0;
      } catch {
        next.hasFinalReport = false;
      }
    }
    if (latest?.api_run_id) {
      try {
        const comparison = await api.compare(latest.api_run_id);
        next.hasComparison = !!comparison.has_comparison;
      } catch {
        next.hasComparison = false;
      }
    }
    setCtx(next);
  }, [persist]);

  useEffect(() => {
    if (!session || !projectsLoaded) return;
    if (projects.includes(session.project)) {
      setProject(session.project);
      refreshProgress(session);
    } else {
      // Demo project deleted server-side — drop the stale session.
      persist(null);
      setNotice("The previous demo project no longer exists.");
    }
  }, [session?.project, projectsLoaded]); // eslint-disable-line

  async function createDemo() {
    if (!selected) return;
    setCreating(true); setError(""); setNotice("");
    try {
      const result = await api.createDemoProject(selected);
      const s = newDemoSession(result.project, result.scenario);
      persist(s);
      setProject(result.project);
      setNotice(
        `Created synthetic demo project ${result.project} ` +
        `(${result.file_count} files). All data is synthetic.`);
      navigate(`/projects/${encodeURIComponent(result.project)}/evidence/quality`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setCreating(false);
    }
  }

  async function applyCorrection() {
    if (!session || session.scenario !== "flawed") return;
    setCreating(true);
    setError("");
    setNotice("");
    try {
      const result = await api.applyDemoCorrection(session.project);
      setNotice(
        `Corrected synthetic evidence applied. ` +
        `${result.files_replaced.length} files replaced. ` +
        `Run readiness again before re-auditing.`);
      await refreshProgress(session);
      navigate(`/projects/${encodeURIComponent(session.project)}/evidence/quality`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setCreating(false);
    }
  }

  async function resetDemo() {
    if (!session) return;
    if (!window.confirm(
      `Delete synthetic demo project ${session.project}? ` +
      "This cannot be undone. Real projects are never affected.")) return;
    setResetting(true); setError(""); setNotice("");
    try {
      await api.resetDemoProject(session.project);
      persist(null);
      setNotice(`Demo project ${session.project} deleted.`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setResetting(false);
    }
  }

  async function openStep(step: DemoStep) {
    if (!session) return;
    setProject(session.project);
    let s = session;
    if (step.viewMarksComplete) {
      s = markStepComplete(s, step.id);
    }
    if (step.id === "readiness" || step.id === "corrected_readiness") {
      // Record the manifest hash this readiness check ran against; a later
      // evidence change produces a different hash and re-opens the step.
      try {
        const r = await api.readiness(s.project);
        if (r.manifest_sha256) {
          if (step.id === "readiness") {
            s = updateSession(s,
              { readinessManifestSha256: r.manifest_sha256 });
          } else {
            s = updateSession(s,
              { correctedReadinessManifestSha256: r.manifest_sha256 });
          }
          setManifestSha(r.manifest_sha256);
        }
      } catch { /* readiness endpoint unavailable — step stays open */ }
    }
    persist(s);
    navigate(step.route);
  }

  const stepStates: StepState[] = useMemo(() => {
    const fullCtx: DemoProgressContext = { ...ctx, manifestSha256: manifestSha };
    const states = DEMO_STEPS.map((step) => ({
      step,
      complete: isStepComplete(step.id, session, fullCtx),
      current: false,
    }));
    const firstOpen = states.findIndex((s) => !s.complete);
    if (firstOpen >= 0) states[firstOpen].current = true;
    return states;
  }, [session, ctx, manifestSha]);

  const recommended = scenarios.find((s) => s.id === selected)
    ?? scenarios.find((s) => s.id === "flawed");
  const injectSelected = selected === "inject";

  return (
    <section className="demo-page">
      <div className="demo-page-heading">
        <div>
          <h1>Guided demo</h1>
          <p className="page-subtitle">Provision an isolated synthetic project and follow the actual audit workflow.</p>
        </div>
        <Link to="/presentation" className="btn btn-secondary btn-md">
          <span aria-hidden>▶</span> Presenter mode
        </Link>
      </div>
      <div className="card">
        <p className="hint">
          Demonstration projects contain <strong>synthetic data only</strong>.
          They are created as separate <code>demo_*</code> projects and can
          never overwrite real projects, evidence or audit history.
        </p>
        {notice && <p className="ok">{notice}</p>}
        {error && <p className="error">{error}</p>}
        {scenariosError && <p className="error">{scenariosError}</p>}

        {preflight && (
          <details className="hint" style={{ marginBottom: "0.5rem" }}>
            <summary>
              Demo preflight: {preflight.ready ? "ready" : "issues found"}
              {preflight.offline_fallback
                ? " · offline scripted mode (no model key)" : ""}
            </summary>
            <ul className="plain">
              {Object.entries(preflight.checks).map(([k, c]) => (
                <li key={k}>
                  {c.ok ? "✓" : "✗"} {k}: {c.detail}
                </li>
              ))}
            </ul>
            {preflight.checklist && (
              <>
                <p className="hint" style={{ marginBottom: "0.25rem" }}>
                  <strong>Demonstration checklist</strong> — verify before
                  presenting the golden path:
                </p>
                <ul className="plain">
                  {Object.entries(preflight.checklist).map(([k, c]) => (
                    <li key={k}>
                      {c.ok ? "✓" : "✗"} {k.replace(/_/g, " ")}: {c.detail}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </details>
        )}

        {!session ? (
          <>
            <h2>Choose a scenario</h2>
            <div className="scenario-grid">
              {scenarios.map((s) => (
                <ScenarioCard key={s.id} scenario={s}
                              selected={selected === s.id}
                              onSelect={setSelected} />
              ))}
            </div>
            {!scenarios.length && !scenariosError &&
              <p className="hint">Loading scenarios…</p>}
            {recommended && (
              <p className="hint">
                Recommended mode for {recommended.title}:{" "}
                <strong>{recommended.recommended_mode}</strong>.
                {injectSelected &&
                  " Live mode is required to demonstrate the AI's real " +
                  "resistance to prompt injection — it uses Gemini and its " +
                  "configured API quota."}
              </p>
            )}
            {!canManage && (
              <p className="hint">Your role can view this page but cannot
                create or modify demo projects — sign in as a project
                manager or administrator.</p>
            )}
            <button onClick={createDemo}
                    disabled={!selected || creating || !canManage}>
              {creating ? "Creating…" : "Create synthetic demo project"}
            </button>
          </>
        ) : (
          <>
            <h2>Your FieldProof demonstration</h2>
            <p>
              Synthetic project · <code>{session.project}</code>{" "}
              <span className="badge demo-badge">DEMO</span>{" "}
              <span className="hint">scenario: {session.scenario}</span>
            </p>
            <DemoStepper states={stepStates} onOpen={openStep}
                         busy={creating} />
            {session.scenario === "flawed" && !ctx.correctionApplied && (
              <div className="card">
                <h3>Correct the synthetic evidence</h3>
                <p>
                  The flawed project contains seeded documentation and
                  evidence defects. Apply the corrected synthetic evidence
                  pack to replace the generated survey files, then check
                  readiness and re-audit.
                </p>
                <p className="hint">
                  This action is restricted to the current synthetic demo
                  project. It does not modify real projects.
                </p>
                <button onClick={applyCorrection}
                        disabled={creating || !canManage}>
                  {creating
                    ? "Applying correction…"
                    : "Apply corrected evidence pack"}
                </button>
              </div>
            )}
            <p>
              <button className="link" onClick={() => persist(null)}>
                Start a different scenario
              </button>{" "}
              <button className="link" onClick={resetDemo}
                      disabled={resetting || !canManage}>
                {resetting ? "Deleting…" : "Delete this demo project"}
              </button>
            </p>
          </>
        )}
      </div>
    </section>
  );
}
