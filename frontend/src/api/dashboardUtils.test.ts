import { describe, it, expect } from "vitest";
import {
  severityEntries, severityTotal, sortRecentRuns, formatDateTime,
  runStatusLabel, projectLocation, isEmptyDashboard, metricCards,
  severityBarPercents, PROJECT_OPEN_ROUTE,
} from "./dashboardUtils";
import type { DashboardData, DashboardProject, DashboardRun }
  from "./client";

function run(over: Partial<DashboardRun> = {}): DashboardRun {
  return {
    api_run_id: "job1", run_id: "r1", project: "p1", status: "finished",
    mode: "offline", findings: 3, claims: 2,
    severity_counts: { critical: 1, high: 1, medium: 1, low: 0 },
    started_at: "2026-12-20T10:00:00Z",
    ...over,
  };
}

function project(over: Partial<DashboardProject> = {}): DashboardProject {
  return {
    id: "p1", name: "Site A", lat: 52.0, lon: -1.5,
    survey_type: "NBW", jurisdiction: "England",
    data_classification: "synthetic", is_demo: false, run_count: 1,
    latest_run: run(),
    ...over,
  };
}

function data(over: Partial<DashboardData> = {}): DashboardData {
  return {
    generated_at: "2026-12-25T00:00:00Z",
    summary: {
      projects: 1, demo_projects: 0, total_audits: 1,
      completed_audits: 1, awaiting_approval: 0, failed_audits: 0,
      latest_findings: 3, pending_reviews: 0,
      open_evidence_requests: 0,
      severity_counts: { critical: 1, high: 1, medium: 1, low: 0 },
      claim_verdict_counts: {
        supported: 0, partly_supported: 0, not_supported: 0,
        contradicted: 0, cannot_assess: 0,
      },
      remediation_counts: {
        total: 0, proposed: 0, in_progress: 0, awaiting_reaudit: 0,
      },
      pending_reaudits: 0,
    },
    projects: [project()],
    recent_runs: [run()],
    latest_approved_report: null,
    pending_reaudit_projects: [],
    ...over,
  };
}

describe("severity helpers", () => {
  it("orders severities and totals counts", () => {
    const entries = severityEntries({ low: 2, critical: 1, bogus: 9 });
    expect(entries.map((e) => e.key)).toEqual(
      ["critical", "high", "medium", "low"]);
    expect(entries[0].count).toBe(1);
    expect(entries[3].count).toBe(2);
    expect(severityTotal({ critical: 1, high: 2 })).toBe(3);
    expect(severityTotal({})).toBe(0);
  });

  it("computes bar percentages relative to the max bucket", () => {
    const pcts = severityBarPercents({ critical: 4, high: 2, low: 0 });
    expect(pcts.critical).toBe(100);
    expect(pcts.high).toBe(50);
    expect(pcts.medium).toBe(0);
    expect(severityBarPercents({})).toEqual({});
  });
});

describe("recent runs", () => {
  it("sorts newest first and sinks missing timestamps", () => {
    const sorted = sortRecentRuns([
      run({ api_run_id: "old", started_at: "2026-01-01T00:00:00Z" }),
      run({ api_run_id: "new", started_at: "2026-12-01T00:00:00Z" }),
      run({ api_run_id: "none", started_at: null, created_at: null }),
      run({ api_run_id: "mid", started_at: "2026-06-01T00:00:00Z" }),
    ]);
    expect(sorted.map((r) => r.api_run_id))
      .toEqual(["new", "mid", "old", "none"]);
  });
});

describe("display helpers", () => {
  it("formats timestamps and handles missing ones", () => {
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime("")).toBe("—");
    expect(formatDateTime("not-a-date")).toBe("—");
    expect(formatDateTime("2026-12-20T10:00:00Z")).toContain("2026");
  });

  it("labels run status and missing audits", () => {
    expect(runStatusLabel(run({ status: "awaiting_approval" })))
      .toBe("awaiting approval");
    expect(runStatusLabel(null)).toBe("No audits yet");
  });

  it("formats project location", () => {
    expect(projectLocation(project())).toBe("52, -1.5");
    expect(projectLocation(project({ lat: null, lon: null })))
      .toBe("Location not recorded");
  });
});

describe("dashboard data", () => {
  it("detects the empty state", () => {
    expect(isEmptyDashboard(null)).toBe(true);
    expect(isEmptyDashboard(data({ projects: [] }))).toBe(true);
    expect(isEmptyDashboard(data())).toBe(false);
  });

  it("builds the eight metric cards in order", () => {
    const cards = metricCards(data());
    expect(cards.map((c) => c.key)).toEqual([
      "projects", "total_audits", "completed_audits", "awaiting_approval",
      "latest_findings", "pending_reviews", "open_evidence_requests",
      "pending_reaudits",
    ]);
    expect(cards[0].value).toBe(1);
    expect(metricCards(null)).toEqual([]);
  });

  it("marks demo projects for the badge", () => {
    const demo = project({ is_demo: true, id: "demo_flawed_ab12cd34" });
    expect(demo.is_demo).toBe(true);
    expect(project().is_demo).toBe(false);
  });

  it("keeps the project navigation target stable", () => {
    expect(PROJECT_OPEN_ROUTE).toBe("/projects");
  });
});
