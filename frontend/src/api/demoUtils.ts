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
    id: "create", title: "Create synthetic project",
    description: "A separate synthetic project was provisioned; real projects " +
      "and evidence are untouched.",
    route: "", viewMarksComplete: false,
  },
  {
    id: "readiness", title: "Inspect evidence readiness",
    description: "Check reports, CSVs, coordinates and GeoJSON before auditing.",
    route: "/readiness", viewMarksComplete: true,
  },
  {
    id: "audit", title: "Run the audit",
    description: "Offline mode uses scripted model responses and is not " +
      "representative of live AI judgement; live mode uses Gemini and its " +
      "configured API quota.",
    route: "/audit", viewMarksComplete: true,
  },
  {
    id: "results", title: "Review findings and claims",
    description: "Inspect detected defects and AI verdicts.",
    route: "/findings", viewMarksComplete: true,
  },
  {
    id: "explore", title: "Explore geographic evidence",
    description: "Boundaries, routes, tracks, habitats and observations; " +
      "traceability links findings back to source files.",
    route: "/map", viewMarksComplete: true,
  },
  {
    id: "review", title: "Review and approve",
    description: "Human review workbench and approval workflow.",
    route: "/workbench", viewMarksComplete: true,
  },
  {
    id: "report", title: "Generate the final report",
    description: "PDF provenance, findings and unresolved issues; compare " +
      "against earlier runs.",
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
    case "report":
      return hasStep(session, stepId);
    case "review":
      return !!ctx.hasReviewActivity || hasStep(session, stepId);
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
