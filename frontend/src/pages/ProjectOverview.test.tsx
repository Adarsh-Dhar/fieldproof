import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ProjectOverview from "./ProjectOverview";
import type { DashboardData, DashboardRun,
              ProjectReadiness } from "../api/client";

const readinessMock = vi.hoisted(() => vi.fn());
const dashboardMock = vi.hoisted(() => vi.fn());
const projectRunsMock = vi.hoisted(() => vi.fn());
const projectMetaMock = vi.hoisted(() => vi.fn());

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      readiness: readinessMock,
      dashboard: dashboardMock,
      projectRuns: projectRunsMock,
      projectMeta: projectMetaMock,
    },
  };
});

// The overview only reads runId/runs for its "next action" hint; a fixed
// selection keeps the test focused on the dashboard-driven lookup.
vi.mock("../api/selection", () => ({
  useSelection: () => ({
    projects: ["p1"], projectsLoaded: true, project: "p1",
    setProject: vi.fn(), runId: "run-1",
    runs: [{ api_run_id: "run-1", run_id: "r1", status: "completed" }],
    runsLoaded: true, runsProject: "p1", chooseRun: vi.fn(),
    loadError: "",
  }),
}));

const awaitingRun: DashboardRun = {
  api_run_id: "run-awaiting", run_id: "ra", project: "p1",
  status: "awaiting_approval", mode: "live",
  findings: 3, claims: 4,
  severity_counts: { high: 1 }, verdict_counts: {},
  action_counts: undefined, pending_reviews: 0,
  open_evidence_requests: 0,
};

const dashboard: DashboardData = {
  generated_at: "2026-01-01T00:00:00Z",
  summary: {
    projects: 1, demo_projects: 0, total_audits: 1, completed_audits: 0,
    awaiting_approval: 1, failed_audits: 0, latest_findings: 3,
    pending_reviews: 0, open_evidence_requests: 0,
    severity_counts: { high: 1 },
    claim_verdict_counts: {
      supported: 0, partly_supported: 0, not_supported: 0,
      contradicted: 0, cannot_assess: 0,
    },
    remediation_counts: {
      total: 0, proposed: 0, in_progress: 0, awaiting_reaudit: 0,
    },
    pending_reaudits: 0,
  },
  projects: [{
    id: "p1", name: "Test Wood", lat: null, lon: null,
    survey_type: "nbw", jurisdiction: "england",
    data_classification: "synthetic", is_demo: false,
    run_count: 1, latest_run: awaitingRun,
    latest_completed_run: null,
    latest_approved_run: null,
    awaiting_approval_runs: [awaitingRun],
  }],
  // The awaiting run is deliberately absent from recent_runs — the
  // globally capped list would miss it on a busy dashboard.
  recent_runs: [],
  latest_approved_report: null,
  pending_reaudit_projects: [],
};

const readiness: ProjectReadiness = {
  project: "p1", status: "ready",
  checked_at: "2026-01-01T00:00:00Z",
  manifest_sha256: "abc123",
  summary: { passed: 3, warnings: 0, blockers: 0 },
  checks: [], files: [], diagnostics: [],
} as ProjectReadiness;

function renderOverview() {
  return render(
    <MemoryRouter initialEntries={["/projects/p1"]}>
      <Routes>
        <Route path="/projects/:projectId" element={<ProjectOverview />} />
      </Routes>
    </MemoryRouter>);
}

describe("ProjectOverview", () => {
  beforeEach(() => {
    readinessMock.mockReset().mockResolvedValue(readiness);
    dashboardMock.mockReset().mockResolvedValue(dashboard);
    projectRunsMock.mockReset().mockResolvedValue([]);
    projectMetaMock.mockReset().mockResolvedValue({ name: "Test Wood" });
  });

  it("uses the project's awaiting_approval_runs for the next action",
     async () => {
    renderOverview();
    // Without the per-project field this falls through to "Open reports"
    // because recent_runs is empty (the run is beyond the global cap).
    await waitFor(() =>
      expect(screen.getByRole("link",
        { name: "Review audit findings" })).toBeInTheDocument());
    expect(screen.queryByRole("link", { name: "Open reports" }))
      .not.toBeInTheDocument();
  });
});
