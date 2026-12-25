import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api, ApiError,
  type DemoScenario, type RunRef,
} from "../api/client";
import { useSelection } from "../api/selection";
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

  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [scenariosError, setScenariosError] = useState("");
  const [selected, setSelected] = useState("");
  const [session, setSession] = useState<DemoSession | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [ctx, setCtx] = useState<DemoProgressContext>({ projectExists: false });
  const [manifestSha, setManifestSha] = useState("");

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
    if (latest?.api_run_id) {
      try {
        const wb = await api.reviewWorkbench(latest.api_run_id);
        next.hasReviewActivity =
          wb.review_events.length > 0 ||
          wb.evidence_requests.length > 0 ||
          ["approve", "reject"].includes(
            String(wb.approval?.decision ?? ""));
      } catch { /* run may have no review data yet */ }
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
      navigate("/readiness");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setCreating(false);
    }
  }

  async function openStep(step: DemoStep) {
    if (!session) return;
    setProject(session.project);
    let s = session;
    if (step.viewMarksComplete) {
      s = markStepComplete(s, step.id);
    }
    if (step.id === "readiness") {
      // Record the manifest hash this readiness check ran against; a later
      // evidence change produces a different hash and re-opens the step.
      try {
        const r = await api.readiness(s.project);
        if (r.manifest_sha256) {
          s = updateSession(s, { readinessManifestSha256: r.manifest_sha256 });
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
    <section>
      <h1>Guided demo</h1>
      <div className="card">
        <p className="hint">
          Demonstration projects contain <strong>synthetic data only</strong>.
          They are created as separate <code>demo_*</code> projects and can
          never overwrite real projects, evidence or audit history.
        </p>
        {notice && <p className="ok">{notice}</p>}
        {error && <p className="error">{error}</p>}
        {scenariosError && <p className="error">{scenariosError}</p>}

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
            <button onClick={createDemo} disabled={!selected || creating}>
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
            <p>
              <button className="link" onClick={() => persist(null)}>
                Start a different scenario
              </button>
            </p>
          </>
        )}
      </div>
    </section>
  );
}
