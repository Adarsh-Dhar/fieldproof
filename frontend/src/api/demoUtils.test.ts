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
    expect(isStepComplete("report", sess, baseCtx)).toBe(false);
    sess = markStepComplete(sess, "report");
    expect(isStepComplete("report", sess, baseCtx)).toBe(true);
  });

  it("review completes on backend review/approval activity", () => {
    expect(isStepComplete("review", s(), baseCtx)).toBe(true);
    expect(isStepComplete("review", s(),
      { ...baseCtx, hasReviewActivity: false })).toBe(false);
    const viewed = markStepComplete(s(), "review");
    expect(isStepComplete("review", viewed,
      { ...baseCtx, hasReviewActivity: false })).toBe(true);
  });

  it("markStepComplete is idempotent", () => {
    const sess = s();
    const once = markStepComplete(sess, "explore");
    const twice = markStepComplete(once, "explore");
    expect(twice.completedSteps.filter((x) => x === "explore")).toHaveLength(1);
  });
});

describe("walkthrough definition", () => {
  it("defines seven ordered steps with real routes", () => {
    expect(DEMO_STEPS).toHaveLength(7);
    expect(DEMO_STEPS.map((s) => s.id)).toEqual([
      "create", "readiness", "audit", "results", "explore", "review",
      "report",
    ]);
    const routes = DEMO_STEPS.filter((s) => s.route).map((s) => s.route);
    for (const r of routes) expect(r.startsWith("/")).toBe(true);
    expect(DEMO_STEPS[0].route).toBe("");
  });
});
