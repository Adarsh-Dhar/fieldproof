import { describe, it, expect, beforeEach } from "vitest";
import {
  DEMO_SESSION_KEY, DEMO_STEPS, clearDemoSession, isStepComplete,
  loadDemoSession, markStepComplete, newDemoSession, saveDemoSession,
  updateSession, type DemoProgressContext,
} from "./demoUtils";

function memStorage(): Storage {
  const m = new Map<string, string>();
  return {
    get length() { return m.size; },
    clear: () => m.clear(),
    getItem: (k: string) => m.get(k) ?? null,
    key: (i: number) => [...m.keys()][i] ?? null,
    removeItem: (k: string) => { m.delete(k); },
    setItem: (k: string, v: string) => { m.set(k, String(v)); },
  } as Storage;
}

const baseCtx: DemoProgressContext = {
  projectExists: true, manifestSha256: "sha-current",
  runs: [{ api_run_id: "job1", run_id: "r1", status: "finished" }],
  latestRunStatus: "finished", hasReviewActivity: true,
};

describe("demo session persistence", () => {
  let storage: Storage;
  beforeEach(() => { storage = memStorage(); });

  it("round-trips a session", () => {
    const s = newDemoSession("demo_flawed_ab12", "flawed");
    saveDemoSession(s, storage);
    const loaded = loadDemoSession(storage);
    expect(loaded).toEqual(s);
    expect(loaded?.completedSteps).toContain("create");
  });

  it("returns null for missing or malformed data", () => {
    expect(loadDemoSession(storage)).toBeNull();
    storage.setItem(DEMO_SESSION_KEY, "{not json");
    expect(loadDemoSession(storage)).toBeNull();
    storage.setItem(DEMO_SESSION_KEY, JSON.stringify({ version: 99 }));
    expect(loadDemoSession(storage)).toBeNull();
    storage.setItem(DEMO_SESSION_KEY, JSON.stringify({ version: 1 }));
    expect(loadDemoSession(storage)).toBeNull();
  });

  it("drops non-string entries from completedSteps", () => {
    storage.setItem(DEMO_SESSION_KEY, JSON.stringify({
      version: 1, project: "p", scenario: "clean", createdAt: "x",
      completedSteps: ["audit", 42, null],
    }));
    expect(loadDemoSession(storage)?.completedSteps).toEqual(["audit"]);
  });

  it("clears the session", () => {
    saveDemoSession(newDemoSession("p", "clean"), storage);
    clearDemoSession(storage);
    expect(loadDemoSession(storage)).toBeNull();
  });

  it("never stores secrets — only progress fields", () => {
    const s = newDemoSession("demo_clean_x", "clean");
    const raw = JSON.stringify(s);
    expect(raw).not.toMatch(/token|key|secret/i);
    expect(Object.keys(s).sort())
      .toEqual(["completedSteps", "createdAt", "project", "scenario", "version"]);
  });
});

describe("step completion", () => {
  const s = () => updateSession(newDemoSession("demo_p", "flawed"), {
    readinessManifestSha256: "sha-current",
  });

  it("create completes only when the project exists", () => {
    expect(isStepComplete("create", s(), baseCtx)).toBe(true);
    expect(isStepComplete("create", s(), { ...baseCtx, projectExists: false }))
      .toBe(false);
    expect(isStepComplete("create", null, baseCtx)).toBe(false);
  });

  it("readiness requires the stored manifest to match the current one", () => {
    expect(isStepComplete("readiness", s(), baseCtx)).toBe(true);
    // Evidence changed → manifest hash differs → step re-opens.
    expect(isStepComplete("readiness", s(),
      { ...baseCtx, manifestSha256: "sha-new" })).toBe(false);
    expect(isStepComplete("readiness",
      newDemoSession("p", "clean"), baseCtx)).toBe(false);
  });

  it("audit completes when a run exists", () => {
    expect(isStepComplete("audit", s(), baseCtx)).toBe(true);
    expect(isStepComplete("audit", s(), { ...baseCtx, runs: [] }))
      .toBe(false);
  });

  it("results completes when the latest run finished or awaits approval", () => {
    expect(isStepComplete("results", s(), baseCtx)).toBe(true);
    expect(isStepComplete("results", s(),
      { ...baseCtx, latestRunStatus: "awaiting_approval" })).toBe(true);
    expect(isStepComplete("results", s(),
      { ...baseCtx, latestRunStatus: "running" })).toBe(false);
  });

  it("view-based steps complete when marked", () => {
    let sess = s();
    expect(isStepComplete("explore", sess, baseCtx)).toBe(false);
    sess = markStepComplete(sess, "explore");
    expect(isStepComplete("explore", sess, baseCtx)).toBe(true);
    expect(isStepComplete("trace", sess, baseCtx)).toBe(false);
    sess = markStepComplete(sess, "trace");
    expect(isStepComplete("trace", sess, baseCtx)).toBe(true);
  });

  it("claims completes when the claims page was viewed", () => {
    let sess = s();
    expect(isStepComplete("claims", sess, baseCtx)).toBe(false);
    sess = markStepComplete(sess, "claims");
    expect(isStepComplete("claims", sess, baseCtx)).toBe(true);
  });

  it("report requires a verifiably non-empty final report", () => {
    let sess = markStepComplete(s(), "report");
    // Visiting the page alone never completes the step.
    expect(isStepComplete("report", sess, baseCtx)).toBe(false);
    expect(isStepComplete("report", sess,
      { ...baseCtx, hasFinalReport: false })).toBe(false);
    expect(isStepComplete("report", sess,
      { ...baseCtx, hasFinalReport: true })).toBe(true);
  });

  it("review does not complete by visiting the page", () => {
    const session = markStepComplete(s(), "review");
    expect(
      isStepComplete("review", session, {
        ...baseCtx,
        hasReviewActivity: false,
      }),
    ).toBe(false);
  });

  it("review completes after actual backend review activity", () => {
    expect(
      isStepComplete("review", s(), {
        ...baseCtx,
        hasReviewActivity: true,
      }),
    ).toBe(true);
  });

  it("review remains incomplete without a reviewer action", () => {
    expect(
      isStepComplete("review", s(), {
        ...baseCtx,
        hasReviewActivity: false,
      }),
    ).toBe(false);
  });

  it("correction steps track real backend state for flawed demos", () => {
    const flawed = s(); // scenario "flawed"
    const clean = updateSession(newDemoSession("demo_p", "clean"), {
      readinessManifestSha256: "sha-current",
    });
    // Flawed: nothing applied yet.
    expect(isStepComplete("correct", flawed, baseCtx)).toBe(false);
    expect(isStepComplete("corrected_readiness", flawed, baseCtx))
      .toBe(false);
    expect(isStepComplete("reaudit", flawed, baseCtx)).toBe(false);
    expect(isStepComplete("compare", flawed, baseCtx)).toBe(false);
    // After the correction pack is applied.
    const correctedCtx: DemoProgressContext = {
      ...baseCtx, correctionApplied: true, correctedAt: "2026-01-01T00:00:00Z",
    };
    expect(isStepComplete("correct", flawed, correctedCtx)).toBe(true);
    // Corrected readiness needs its own matching manifest hash.
    const withHash = updateSession(flawed, {
      correctedReadinessManifestSha256: "sha-current",
    });
    expect(isStepComplete("corrected_readiness", withHash, correctedCtx))
      .toBe(true);
    // Evidence changed again → hash mismatch → step re-opens.
    expect(isStepComplete("corrected_readiness", withHash, {
      ...correctedCtx, manifestSha256: "sha-newer",
    })).toBe(false);
    // Re-audit and comparison need post-correction backend state.
    expect(isStepComplete("reaudit", flawed, correctedCtx)).toBe(false);
    expect(isStepComplete("reaudit", flawed, {
      ...correctedCtx, hasPostCorrectionRun: true,
    })).toBe(true);
    // Baseline approval gates the comparison step.
    expect(isStepComplete("approve_baseline", flawed, correctedCtx))
      .toBe(false);
    expect(isStepComplete("approve_baseline", flawed, {
      ...correctedCtx, hasApprovedBaseline: true,
    })).toBe(true);
    expect(isStepComplete("compare", flawed, correctedCtx)).toBe(false);
    expect(isStepComplete("compare", flawed, {
      ...correctedCtx, hasApprovedBaseline: true, hasComparison: true,
    })).toBe(true);
    // A comparison without an approved baseline is not a valid walkthrough
    // completion even when comparison data exists.
    expect(isStepComplete("compare", flawed, {
      ...correctedCtx, hasComparison: true,
    })).toBe(false);
    // Non-flawed scenarios have no correction workflow to perform.
    expect(isStepComplete("correct", clean, baseCtx)).toBe(true);
    expect(isStepComplete("corrected_readiness", clean, baseCtx))
      .toBe(true);
    expect(isStepComplete("reaudit", clean, baseCtx)).toBe(true);
    expect(isStepComplete("approve_baseline", clean, baseCtx)).toBe(true);
    expect(isStepComplete("compare", clean, baseCtx)).toBe(true);
  });

  it("markStepComplete is idempotent", () => {
    const sess = s();
    const once = markStepComplete(sess, "explore");
    const twice = markStepComplete(once, "explore");
    expect(twice.completedSteps.filter((x) => x === "explore")).toHaveLength(1);
  });
});

describe("walkthrough definition", () => {
  it("defines fourteen ordered steps with real routes", () => {
    expect(DEMO_STEPS).toHaveLength(14);
    expect(DEMO_STEPS.map((s) => s.id)).toEqual([
      "create", "readiness", "audit", "results", "claims", "explore",
      "trace", "review", "approve_baseline", "correct",
      "corrected_readiness", "reaudit", "compare", "report",
    ]);
    const routes = DEMO_STEPS.filter((s) => s.route).map((s) => s.route);
    for (const r of routes) expect(r.startsWith("/")).toBe(true);
    expect(DEMO_STEPS[0].route).toBe("");
  });
});
