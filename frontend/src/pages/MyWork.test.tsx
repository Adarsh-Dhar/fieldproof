import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import MyWork from "./MyWork";
import type { DashboardData, DashboardRun } from "../api/client";

const dashboardMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: { ...original.api, dashboard: dashboardMock },
  };
});

function run(over: Partial<DashboardRun>): DashboardRun {
  return {
    api_run_id: "r", run_id: "r", project: "p", status: "finished",
    mode: "live", findings: 0, claims: 0,
    severity_counts: {}, pending_reviews: 0, open_evidence_requests: 0,
    ...over,
  } as DashboardRun;
}

const data: DashboardData = {
  generated_at: "2026-01-01T00:00:00Z",
  summary: {
    projects: 3, demo_projects: 0, total_audits: 3, completed_audits: 3,
    awaiting_approval: 1, failed_audits: 0, latest_findings: 6,
    pending_reviews: 4, open_evidence_requests: 3,
    severity_counts: {},
    claim_verdict_counts: {
      supported: 0, partly_supported: 0, not_supported: 0,
      contradicted: 0, cannot_assess: 0,
    },
    remediation_counts: {
      total: 0, proposed: 0, in_progress: 0, awaiting_reaudit: 0,
    },
    pending_reaudits: 1,
  },
  projects: [
    {
      id: "willowmere", name: "Willowmere", lat: null, lon: null,
      survey_type: "NBW", jurisdiction: "England",
      data_classification: "real", is_demo: false, run_count: 1,
      latest_run: run({ api_run_id: "wm-run", project: "willowmere" }),
      latest_completed_run: run({
        api_run_id: "wm-run", project: "willowmere",
        pending_reviews: 3, open_evidence_requests: 2,
      }),
      awaiting_approval_runs: [],
    },
    {
      id: "meadowbrook", name: "Meadowbrook", lat: null, lon: null,
      survey_type: "NBW", jurisdiction: "England",
      data_classification: "real", is_demo: false, run_count: 2,
      latest_run: run({ api_run_id: "mb-run", project: "meadowbrook",
                        status: "awaiting_approval" }),
      latest_completed_run: run({
        api_run_id: "mb-run", project: "meadowbrook",
        pending_reviews: 1,
      }),
      awaiting_approval_runs: [run({
        api_run_id: "mb-appr", project: "meadowbrook",
        status: "awaiting_approval",
      })],
    },
    {
      id: "greenfields", name: "Greenfields", lat: null, lon: null,
      survey_type: "NBW", jurisdiction: "England",
      data_classification: "real", is_demo: false, run_count: 1,
      latest_run: run({ api_run_id: "gf-run", project: "greenfields" }),
      latest_completed_run: run({
        api_run_id: "gf-run", project: "greenfields",
        open_evidence_requests: 1,
      }),
      awaiting_approval_runs: [],
    },
  ],
  recent_runs: [],
  latest_approved_report: null,
  pending_reaudit_projects: [{
    project: "greenfields", project_name: "Greenfields",
    api_run_id: "gf-run", run_id: "gf-run",
    audited_manifest_sha256: "a", current_manifest_sha256: "b",
  }],
};

function renderPage(entry = "/work") {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <MyWork />
    </MemoryRouter>);
}

describe("MyWork", () => {
  beforeEach(() => {
    localStorage.clear();
    dashboardMock.mockReset().mockResolvedValue(data);
  });

  it("lists every project with outstanding work", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Willowmere")).toBeInTheDocument());
    expect(screen.getByText("Meadowbrook")).toBeInTheDocument();
    expect(screen.getByText("Greenfields")).toBeInTheDocument();
  });

  it("links each action to the correct project and run", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Willowmere")).toBeInTheDocument());
    const reviews = screen.getByRole("link", { name: "3 reviews" });
    expect(reviews.getAttribute("href"))
      .toContain("/projects/willowmere/review/queue?run=wm-run");
    const approval = screen.getByRole("link", { name: "Pending" });
    expect(approval.getAttribute("href"))
      .toContain("/projects/meadowbrook/review/approval?run=mb-appr");
    const reaudit = screen.getByRole("link", { name: "Required" });
    expect(reaudit.getAttribute("href"))
      .toContain("/projects/greenfields/review/reaudit?run=gf-run");
  });

  it("metric cards filter the action list", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Willowmere")).toBeInTheDocument());
    await userEvent.click(
      screen.getByRole("button", { name: /Pending reviews/ }));
    expect(screen.getByText("Willowmere")).toBeInTheDocument();
    expect(screen.getByText("Meadowbrook")).toBeInTheDocument();
    expect(screen.queryByText("Greenfields")).not.toBeInTheDocument();
  });

  it("honours the ?filter= deep link", async () => {
    renderPage("/work?filter=approvals");
    await waitFor(() =>
      expect(screen.getByText("Meadowbrook")).toBeInTheDocument());
    expect(screen.queryByText("Willowmere")).not.toBeInTheDocument();
    expect(screen.queryByText("Greenfields")).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing is outstanding", async () => {
    dashboardMock.mockResolvedValueOnce({
      ...data,
      projects: data.projects.map((p) => ({
        ...p,
        latest_completed_run: p.latest_completed_run
          ? { ...p.latest_completed_run,
              pending_reviews: 0, open_evidence_requests: 0 }
          : null,
        awaiting_approval_runs: [],
      })),
      pending_reaudit_projects: [],
    });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Nothing outstanding")).toBeInTheDocument());
  });
});
