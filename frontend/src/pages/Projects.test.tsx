import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Projects from "./Projects";
import type { DashboardData } from "../api/client";

const dashboardMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: { ...original.api, dashboard: dashboardMock },
  };
});

const data: DashboardData = {
  generated_at: "2026-01-01T00:00:00Z",
  summary: {
    projects: 2, demo_projects: 0, total_audits: 2, completed_audits: 1,
    awaiting_approval: 0, failed_audits: 0, latest_findings: 3,
    pending_reviews: 1, open_evidence_requests: 0,
    severity_counts: {},
    claim_verdict_counts: {
      supported: 0, partly_supported: 0, not_supported: 0,
      contradicted: 0, cannot_assess: 0,
    },
    remediation_counts: {
      total: 0, proposed: 0, in_progress: 0, awaiting_reaudit: 0,
    },
    pending_reaudits: 0,
  },
  projects: [
    {
      id: "alpha", name: "Alpha Wood", lat: 52.1, lon: -1.2,
      survey_type: "NBW", jurisdiction: "England",
      data_classification: "real", is_demo: false, run_count: 1,
      latest_run: {
        api_run_id: "a1", run_id: "a1", project: "alpha",
        status: "finished", mode: "live", findings: 3, claims: 2,
        severity_counts: {}, pending_reviews: 1,
        open_evidence_requests: 0,
      },
      latest_completed_run: null,
      awaiting_approval_runs: [],
    },
    {
      id: "beta", name: "Beta Fen", lat: null, lon: null,
      survey_type: "", jurisdiction: "",
      data_classification: "synthetic", is_demo: true, run_count: 0,
      latest_run: null, latest_completed_run: null,
      awaiting_approval_runs: [],
    },
  ],
  recent_runs: [], latest_approved_report: null,
  pending_reaudit_projects: [],
};

function renderPage() {
  return render(
    <MemoryRouter>
      <Projects />
    </MemoryRouter>);
}

describe("Projects", () => {
  beforeEach(() => {
    localStorage.clear();
    dashboardMock.mockReset().mockResolvedValue(data);
  });

  it("renders the grid view by default", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Alpha Wood")).toBeInTheDocument());
    expect(screen.getByText("Beta Fen")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("switches to table view and persists the preference", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Alpha Wood")).toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(localStorage.getItem("fp_projects_view")).toBe("table");
    const table = await screen.findByRole("table");
    expect(table).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Project" }))
      .toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Outstanding actions" }))
      .toBeInTheDocument();
    // Both projects appear in the table too.
    expect(screen.getAllByText("Alpha Wood").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Beta Fen").length).toBeGreaterThan(0);
  });

  it("restores the persisted view on mount", async () => {
    localStorage.setItem("fp_projects_view", "table");
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("table")).toBeInTheDocument());
  });

  it("search filters both views", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Alpha Wood")).toBeInTheDocument());
    await userEvent.type(
      screen.getByLabelText("Search projects"), "beta");
    await waitFor(() =>
      expect(screen.queryByText("Alpha Wood")).not.toBeInTheDocument());
    expect(screen.getByText("Beta Fen")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    await waitFor(() =>
      expect(screen.getByRole("table")).toBeInTheDocument());
    expect(screen.queryByText("Alpha Wood")).not.toBeInTheDocument();
    expect(screen.getByText("Beta Fen")).toBeInTheDocument();
  });
});
