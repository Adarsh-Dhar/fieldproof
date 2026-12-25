import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Findings from "./Findings";
import type { Finding, ReviewWorkbenchData } from "../api/client";

const findingsMock = vi.hoisted(() => vi.fn());
const actionsMock = vi.hoisted(() => vi.fn());
const workbenchMock = vi.hoisted(() => vi.fn());

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      findings: findingsMock,
      actions: actionsMock,
      reviewWorkbench: workbenchMock,
    },
  };
});

vi.mock("../api/selection", () => ({
  useSelection: () => ({
    runId: "run-1", runs: [], runsLoaded: true, chooseRun: vi.fn(),
    Selectors: () => null, project: "p1", projects: ["p1"],
    projectsLoaded: true, setProject: vi.fn(), loadError: "",
  }),
}));

const finding: Finding = {
  id: "F-1", node: "coverage", rule: "cov-1",
  rule_title: "Coverage gap", subject: "Zone A",
  severity: "high", status: "open",
  message: "Survey coverage below threshold.",
  evidence: ["EV-1"],
};

const otherFinding: Finding = {
  ...finding, id: "F-2", message: "Different finding.",
};

const workbench: ReviewWorkbenchData = {
  run_id: "run-1", project: "p1", locked: false,
  approval: {}, findings: [finding, otherFinding], actions: [],
  claims: [], latest_reviews: {}, review_events: [
    {
      event_id: "e1", finding_id: "F-1", run_id: "run-1",
      reviewer: "Ada Ecologist", declared_role: "ecologist",
      decision: "confirm", rationale: "Verified against field notes.",
      evidence_ids: ["EV-1"], timestamp: "2026-01-02T00:00:00Z",
    },
    {
      event_id: "e2", finding_id: "F-2", run_id: "run-1",
      reviewer: "Bob", declared_role: "",
      decision: "dispute", rationale: "OTHER FINDING HISTORY",
      evidence_ids: [], timestamp: "2026-01-02T01:00:00Z",
    },
  ],
  evidence_requests: [{
    id: "er1", run_id: "run-1", finding_id: "F-1",
    request_type: "additional_survey", description: "Repeat survey needed",
    reviewer: "Ada", created_at: "2026-01-02T00:00:00Z", status: "open",
  }],
  dispositions: {}, has_comparison: false, comparison: {},
  pending_comparison: [], claims_requiring_review: [],
  summary: {
    awaiting_review: 0, confirmed: 1, disputed: 0, not_applicable: 0,
    resolved: 0, evidence_requests_open: 1,
    comparison_requires_review: 0,
  },
  evidence_manifest_sha256: "abc",
};

describe("Findings drawer", () => {
  beforeEach(() => {
    findingsMock.mockReset().mockResolvedValue([finding, otherFinding]);
    actionsMock.mockReset().mockResolvedValue([]);
    workbenchMock.mockReset().mockResolvedValue(workbench);
  });

  it("opens and shows only the selected finding's review history",
     async () => {
    render(
      <MemoryRouter>
        <Findings />
      </MemoryRouter>);
    await waitFor(() =>
      expect(screen.getByText("F-1")).toBeInTheDocument());
    await userEvent.click(screen.getByText("F-1"));
    await waitFor(() =>
      expect(screen.getByText(/finding detail/)).toBeInTheDocument());
    await waitFor(() =>
      expect(screen.getByText(/Ada Ecologist/)).toBeInTheDocument());
    expect(screen.getByText("Verified against field notes."))
      .toBeInTheDocument();
    expect(screen.getByText("Repeat survey needed")).toBeInTheDocument();
    // The other finding's review event must not leak into this drawer.
    expect(screen.queryByText("OTHER FINDING HISTORY"))
      .not.toBeInTheDocument();
    expect(workbenchMock).toHaveBeenCalledWith("run-1");
  });
});
