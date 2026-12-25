// Guided-demo session helpers: localStorage persistence and step
// completion rules. Pure functions so they can be unit-tested; no API keys
// or evidence content is ever stored here.
import type { RunRef } from "./client";

export const DEMO_SESSION_KEY = "fp_demo_session";
export const DEMO_SESSION_VERSION = 1;

export interface DemoSession {
  version: number;
  project: string;
  scenario: string;
  createdAt: string;
  /** Step ids the user completed or explicitly viewed. */
  completedSteps: string[];
  /** Manifest hash the readiness check ran against; a changed manifest
   *  invalidates the readiness step. */
  readinessManifestSha256?: string;
  /** Manifest hash recorded when readiness was re-checked after the
   *  correction pack was applied. */
  correctedReadinessManifestSha256?: string;
  /** Latest audit run observed for the demo project. */
  latestRunId?: string;
}

export interface DemoStep {
  id: string;
  title: string;
  description: string;
  /** Route opened by the step's action; "" for the auto-completed
   *  project-creation step. */
  route: string;
  /** True when visiting the route marks the step as viewed. */
  viewMarksComplete: boolean;
}

export const DEMO_STEPS: DemoStep[] = [
  {
    id: "create",
    title: "Create synthetic project",
    description: "Provision an isolated synthetic project.",
    route: "", viewMarksComplete: false,
  },
  {
    id: "readiness",
    title: "Inspect evidence readiness",
    description: "Check files, metadata, CSVs and GeoJSON.",
    route: "/readiness", viewMarksComplete: true,
  },
  {
    id: "audit",
    title: "Run the initial audit",
    description: "Execute the first audit against the submitted evidence.",
    route: "/audit", viewMarksComplete: false,
  },
  {
    id: "results",
    title: "Review initial findings",
    description: "Inspect the generated findings and claim assessments.",
    route: "/findings", viewMarksComplete: false,
  },
  {
    id: "claims",
    title: "Inspect extracted claims",
    description:
      "Open a contradicted claim and follow its supporting and opposing evidence.",
    route: "/claims", viewMarksComplete: true,
  },
  {
    id: "explore",
    title: "Explore geographic evidence",
    description: "Review map layers, tracks and observations.",
    route: "/map", viewMarksComplete: true,
  },
  {
    id: "trace",
    title: "Trace evidence provenance",
    description: "Follow findings and claims back to their source records.",
    route: "/trace", viewMarksComplete: true,
  },
  {
    id: "review",
    title: "Perform human review",
    description: "Record a genuine finding review or audit decision.",
    route: "/workbench", viewMarksComplete: false,
  },
  {
    id: "approve_baseline",
    title: "Approve the baseline audit",
    description:
      "Record the initial reviewer decision before comparing the re-audit.",
    route: "/approval", viewMarksComplete: false,
  },
  {
    id: "correct",
    title: "Correct the synthetic evidence",
    description: "Apply the corrected evidence pack to the flawed demo.",
    route: "", viewMarksComplete: false,
  },
  {
    id: "corrected_readiness",
    title: "Re-check corrected evidence",
    description: "Run readiness against the new evidence manifest.",
    route: "/readiness", viewMarksComplete: false,
  },
  {
    id: "reaudit",
    title: "Run the re-audit",
    description: "Re-ingest the corrected evidence and create a new run.",
    route: "/reaudit", viewMarksComplete: false,
  },
  {
    id: "compare",
    title: "Compare both audits",
    description: "Review resolved, persistent and newly detected issues.",
    route: "/compare", viewMarksComplete: false,
  },
  {
    id: "report",
    title: "Open the final report",
    description: "Inspect and export the final audit report.",
    route: "/report", viewMarksComplete: true,
  },
];

export function loadDemoSession(storage: Storage = localStorage): DemoSession | null {
  try {
    const raw = storage.getItem(DEMO_SESSION_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw);
    if (!s || typeof s !== "object") return null;
    if (s.version !== DEMO_SESSION_VERSION) return null;
    if (typeof s.project !== "string" || !s.project) return null;
    if (typeof s.scenario !== "string" || !s.scenario) return null;
    return {
      version: DEMO_SESSION_VERSION,
      project: s.project,
      scenario: s.scenario,
      createdAt: typeof s.createdAt === "string" ? s.createdAt : "",
      completedSteps: Array.isArray(s.completedSteps)
        ? s.completedSteps.filter((x: any) => typeof x === "string")
        : [],
      readinessManifestSha256:
        typeof s.readinessManifestSha256 === "string"
          ? s.readinessManifestSha256 : undefined,
      correctedReadinessManifestSha256:
        typeof s.correctedReadinessManifestSha256 === "string"
          ? s.correctedReadinessManifestSha256 : undefined,
      latestRunId: typeof s.latestRunId === "string" ? s.latestRunId : undefined,
    };
  } catch {
    return null; // malformed JSON or storage failure — start fresh
  }
}

export function saveDemoSession(session: DemoSession,
                               storage: Storage = localStorage): void {
  try {
    storage.setItem(DEMO_SESSION_KEY, JSON.stringify(session));
  } catch { /* storage full/blocked — progress just won't persist */ }
}

export function clearDemoSession(storage: Storage = localStorage): void {
  try {
    storage.removeItem(DEMO_SESSION_KEY);
  } catch { /* ignore */ }
}

export function newDemoSession(project: string, scenario: string): DemoSession {
  return {
    version: DEMO_SESSION_VERSION,
    project,
    scenario,
    createdAt: new Date().toISOString(),
    completedSteps: ["create"],
  };
}

/** Context the page gathers from the backend to evaluate step state. */
export interface DemoProgressContext {
  /** Project still exists on the server. */
  projectExists: boolean;
  /** Current readiness manifest hash ("" when unknown). */
  manifestSha256?: string;
  /** Audit runs for the demo project. */
  runs?: RunRef[];
  /** Status of the latest run (finished / awaiting_approval / …). */
  latestRunStatus?: string;
  /** A human review event, disposition or approval exists for the run. */
  hasReviewActivity?: boolean;
  /** The corrected evidence pack has been applied to the demo project. */
  correctionApplied?: boolean;
  /** Timestamp recorded when the correction was applied. */
  correctedAt?: string;
  /** A run created after the correction finished or awaits approval. */
  hasPostCorrectionRun?: boolean;
  /** The latest run has a structured re-audit comparison. */
  hasComparison?: boolean;
  /** The final run actually returned a non-empty report. */
  hasFinalReport?: boolean;
  /** The first (baseline) run carries an approve decision. */
  hasApprovedBaseline?: boolean;
}

function hasStep(session: DemoSession, id: string): boolean {
  return session.completedSteps.includes(id);
}

/**
 * Whether a step is complete. View-based steps rely on the recorded visit;
 * readiness additionally requires the stored manifest hash to match the
 * current one, so changed evidence forces a fresh check.
 */
export function isStepComplete(stepId: string, session: DemoSession | null,
                               ctx: DemoProgressContext): boolean {
  if (!session) return false;
  switch (stepId) {
    case "create":
      return ctx.projectExists && !!session.project;
    case "readiness":
      return !!session.readinessManifestSha256 &&
        !!ctx.manifestSha256 &&
        session.readinessManifestSha256 === ctx.manifestSha256;
    case "audit":
      return (ctx.runs?.length ?? 0) > 0 || !!session.latestRunId;
    case "results":
      return ctx.latestRunStatus === "finished" ||
        ctx.latestRunStatus === "awaiting_approval";
    case "explore":
    case "trace":
      return hasStep(session, stepId);
    case "report":
      // Visiting the report page is not enough — the step completes only
      // once the final run verifiably produced a non-empty report.
      return !!ctx.hasFinalReport;
    case "review":
      // Only genuine backend review activity completes this step —
      // opening the workbench page must not.
      return !!ctx.hasReviewActivity;
    case "approve_baseline":
      return session.scenario !== "flawed" || !!ctx.hasApprovedBaseline;
    case "correct":
      // Non-flawed scenarios have no correction step to perform.
      return session.scenario !== "flawed" || !!ctx.correctionApplied;
    case "corrected_readiness":
      return session.scenario !== "flawed" ||
        (!!ctx.correctionApplied &&
         !!session.correctedReadinessManifestSha256 &&
         !!ctx.manifestSha256 &&
         session.correctedReadinessManifestSha256 ===
           ctx.manifestSha256);
    case "reaudit":
      return session.scenario !== "flawed" || !!ctx.hasPostCorrectionRun;
    case "compare":
      // A valid baseline comparison requires the first audit to have been
      // reviewer-approved — otherwise the diff has no accepted baseline.
      return session.scenario !== "flawed" ||
        (!!ctx.hasApprovedBaseline && !!ctx.hasComparison);
    default:
      return hasStep(session, stepId);
  }
}

/** Record a step as viewed/completed (idempotent). */
export function markStepComplete(session: DemoSession, stepId: string): DemoSession {
  if (session.completedSteps.includes(stepId)) return session;
  return { ...session, completedSteps: [...session.completedSteps, stepId] };
}

/** Update mutable progress fields, returning a new session. */
export function updateSession(session: DemoSession,
                              patch: Partial<DemoSession>): DemoSession {
  return { ...session, ...patch };
}
