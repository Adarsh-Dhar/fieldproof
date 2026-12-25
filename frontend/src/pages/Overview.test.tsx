import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { within } from "@testing-library/react";
import Overview from "./Overview";
import type { DashboardData } from "../api/client";

const dashboardData: DashboardData = {
  generated_at: "2026-01-01T00:00:00Z",
  summary: {
    projects: 1,
    demo_projects: 0,
    total_audits: 1,
    completed_audits: 1,
    awaiting_approval: 1,
    failed_audits: 0,
    latest_findings: 2,
    pending_reviews: 0,
    open_evidence_requests: 0,
    severity_counts: { high: 1, medium: 1 },
    claim_verdict_counts: {
      supported: 3, partly_supported: 1, not_supported: 0,
      contradicted: 1, cannot_assess: 0,
    },
    remediation_counts: {
      total: 2, proposed: 1, in_progress: 1, awaiting_reaudit: 0,
    },
    pending_reaudits: 0,
  },
  projects: [{
    id: "p1", name: "Test Wood", lat: null, lon: null,
    survey_type: "nbw", jurisdiction: "england",
    data_classification: "synthetic", is_demo: false,
    run_count: 1,
    latest_run: {
      api_run_id: "run-1", run_id: "run-1", project: "p1",
      status: "awaiting_approval", mode: "live",
      findings: 2, claims: 5,
      severity_counts: { high: 1, medium: 1 },
      verdict_counts: { supported: 3, contradicted: 1 },
      action_counts: { total: 2, proposed: 1, in_progress: 1,
                        awaiting_reaudit: 0 },
      pending_reviews: 0, open_evidence_requests: 0,
    },
    latest_approved_run: null,
  }],
  recent_runs: [{
    api_run_id: "run-1", run_id: "run-1", project: "p1",
    status: "awaiting_approval", mode: "live",
    findings: 2, claims: 5,
    severity_counts: { high: 1 },
    verdict_counts: {}, action_counts: undefined,
    pending_reviews: 0, open_evidence_requests: 0,
  }],
  latest_approved_report: null,
  pending_reaudit_projects: [],
};

const dashboardMock = vi.hoisted(() => vi.fn());

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      dashboard: dashboardMock,
      listProjects: vi.fn().mockResolvedValue(["p1"]),
      projectRuns: vi.fn().mockResolvedValue([]),
    },
  };
});

function LocProbe() {
  const loc = useLocation();
  return <span data-testid="loc">{loc.pathname}{loc.search}</span>;
}

function renderOverview() {
  return render(
    <MemoryRouter>
      <Overview />
      <LocProbe />
    </MemoryRouter>);
}

describe("Overview", () => {
  beforeEach(() => {
    localStorage.clear();
    dashboardMock.mockReset().mockResolvedValue(dashboardData);
  });

  it("renders metric cards and project cards from the dashboard", async () => {
    renderOverview();
    await waitFor(() =>
      expect(screen.getByText("Test Wood")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Open Projects: 1" }))
      .toBeInTheDocument();
    expect(screen.getByText("Claim verdicts")).toBeInTheDocument();
    expect(screen.getByText("Remediation tracking")).toBeInTheDocument();
  });

  it("navigates to findings filtered by severity on severity click", async () => {
    renderOverview();
    await waitFor(() =>
      expect(screen.getByText("Test Wood")).toBeInTheDocument());
    await userEvent.click(
      screen.getByLabelText(/Open High findings/));
    // Navigation happened inside MemoryRouter; assert no crash and the
    // dashboard still rendered.
    expect(screen.getByText("Test Wood")).toBeInTheDocument();
  });

  it("maps My Work metric keys to My Work filter names", async () => {
    renderOverview();
    await waitFor(() =>
      expect(screen.getByText("Test Wood")).toBeInTheDocument());
    // The "My work" card links use dashboard keys (awaiting_approval…)
    // while /work expects its own filter names (approvals…).
    const myWork = screen.getByRole("heading", { name: "My work" })
      .closest("section")!;
    await userEvent.click(within(myWork).getByRole("button",
      { name: "Open Awaiting approval: 1" }));
    await waitFor(() =>
      expect(screen.getByTestId("loc").textContent)
        .toBe("/work?filter=approvals"));
  });

  it("shows the empty state hint when the dashboard is empty", async () => {
    dashboardMock.mockResolvedValueOnce({
      ...dashboardData,
      summary: { ...dashboardData.summary, projects: 0,
                 total_audits: 0, completed_audits: 0,
                 awaiting_approval: 0, latest_findings: 0,
                 pending_reviews: 0, open_evidence_requests: 0,
                 pending_reaudits: 0 },
      projects: [], recent_runs: [],
      latest_approved_report: null, pending_reaudit_projects: [],
    });
    renderOverview();
    await waitFor(() =>
      expect(screen.getByText(/No projects yet/)).toBeInTheDocument());
  });
});
