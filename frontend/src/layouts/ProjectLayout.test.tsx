import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter, Route, Routes, useLocation, useNavigate,
} from "react-router-dom";
import { ProjectSelectionProvider } from "../context/ProjectSelectionContext";
import { useSelection } from "../api/selection";
import ProjectLayout from "./ProjectLayout";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

const listProjects = vi.fn();
const projectRuns = vi.fn();
const projectMeta = vi.fn();
const readiness = vi.fn();
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      listProjects: (...a: any[]) => listProjects(...a),
      projectRuns: (...a: any[]) => projectRuns(...a),
      projectMeta: (...a: any[]) => projectMeta(...a),
      readiness: (...a: any[]) => readiness(...a),
    },
  };
});

function Probe() {
  const sel = useSelection();
  const loc = useLocation();
  const nav = useNavigate();
  return (
    <div>
      <span data-testid="run">{sel.runId}</span>
      <span data-testid="run-status">
        {sel.runs.find((r) => r.api_run_id === sel.runId)?.status ?? ""}
      </span>
      <span data-testid="search">{loc.search}</span>
      <span data-testid="pathname">{loc.pathname}</span>
      <span data-testid="runs-loaded">{String(sel.runsLoaded)}</span>
      <button onClick={() =>
        nav("/projects/p2/audit/findings?run=run-1")}>
        goto p2 run-1
      </button>
    </div>
  );
}

function renderAt(entry: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <ProjectSelectionProvider>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectLayout />}>
            <Route index element={<Probe />} />
            <Route path="audit/findings" element={<Probe />} />
            <Route path="review/queue" element={<Probe />} />
          </Route>
        </Routes>
      </ProjectSelectionProvider>
    </MemoryRouter>);
}

describe("ProjectLayout run synchronisation", () => {
  beforeEach(() => {
    store.clear();
    listProjects.mockReset().mockResolvedValue(["p1", "p2"]);
    projectRuns.mockReset().mockImplementation(async (p: string) =>
      p === "p1"
        ? [{ api_run_id: "run-1", run_id: "r1", status: "completed" },
           { api_run_id: "run-2", run_id: "r2", status: "completed" }]
        : [{ api_run_id: "run-9", run_id: "r9", status: "completed" }]);
    projectMeta.mockReset().mockResolvedValue({ name: "P" });
    readiness.mockReset().mockResolvedValue(null);
  });

  it("honours a valid ?run= deep link", async () => {
    renderAt("/projects/p1/audit/findings?run=run-1&finding=F-1");
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    // Non-run filters on the deep link are preserved.
    expect(screen.getByTestId("search").textContent)
      .toContain("finding=F-1");
  });

  it("canonicalises a run_id deep link to api_run_id", async () => {
    renderAt("/projects/p1/audit/findings?run=r1");
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    await waitFor(() =>
      expect(screen.getByTestId("search").textContent).toContain("run=run-1"));
  });

  it("strips an invalid ?run= and selects the latest valid run", async () => {
    renderAt("/projects/p1/audit/findings?run=bogus");
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-2"));
    await waitFor(() =>
      expect(screen.getByTestId("search").textContent).not.toContain("bogus"));
  });

  it("switching projects clears run and finding params but keeps the section", async () => {
    renderAt("/projects/p1/review/queue?run=run-1&finding=F-1&severity=high");
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    const sw = await screen.findByLabelText("Switch project");
    await userEvent.selectOptions(sw, "p2");
    await waitFor(() =>
      expect(screen.getByTestId("pathname").textContent)
        .toBe("/projects/p2/review/queue"));
    const search = screen.getByTestId("search").textContent ?? "";
    expect(search).not.toContain("run=");
    expect(search).not.toContain("finding=");
    expect(search).not.toContain("severity=");
    // p2's own latest run is selected — never p1's run-1.
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-9"));
  });

  it("re-validates an identical ?run= value per project", async () => {
    // Both projects expose a run literally named "run-1", but they are
    // different runs (different run_id/status). A deep link applied on
    // p1 must not be assumed valid when navigating to p2.
    projectRuns.mockImplementation(async (p: string) =>
      p === "p1"
        ? [{ api_run_id: "run-1", run_id: "r1", status: "completed" }]
        : [{ api_run_id: "run-1", run_id: "rx", status: "failed" },
           { api_run_id: "run-9", run_id: "r9", status: "completed" }]);
    renderAt("/projects/p1/audit/findings?run=run-1");
    await waitFor(() =>
      expect(screen.getByTestId("run-status").textContent).toBe("completed"));
    await userEvent.click(screen.getByText("goto p2 run-1"));
    await waitFor(() =>
      expect(screen.getByTestId("pathname").textContent)
        .toBe("/projects/p2/audit/findings"));
    // p2's own "run-1" is selected — its status proves the run object is
    // p2's, not a stale carry-over from p1.
    await waitFor(() =>
      expect(screen.getByTestId("run-status").textContent).toBe("failed"));
    expect(screen.getByTestId("run").textContent).toBe("run-1");
    expect(screen.getByTestId("search").textContent).toContain("run=run-1");
  });

  it("strips a ?run= that is invalid for the newly opened project", async () => {
    projectRuns.mockImplementation(async (p: string) =>
      p === "p1"
        ? [{ api_run_id: "run-1", run_id: "r1", status: "completed" }]
        : [{ api_run_id: "run-9", run_id: "r9", status: "completed" }]);
    renderAt("/projects/p1/audit/findings?run=run-1");
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    await userEvent.click(screen.getByText("goto p2 run-1"));
    await waitFor(() =>
      expect(screen.getByTestId("pathname").textContent)
        .toBe("/projects/p2/audit/findings"));
    // "run-1" does not exist on p2: the param is stripped and p2's latest
    // valid run is selected instead of keeping p1's stale selection.
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-9"));
    await waitFor(() =>
      expect(screen.getByTestId("search").textContent).not.toContain("run="));
  });

  it("never selects an unknown projectId — no projectRuns loop", async () => {
    // Regression: /projects/<run-id-or-stale>/… used to setProject() the
    // bogus id; fetchRuns() 404 cleared it, the layout restored it, and
    // the pair looped projectRuns requests at fetch speed.
    projectRuns.mockRejectedValue(new Error("404"));
    renderAt("/projects/ghost/audit/findings");
    await screen.findByText("Project not found");
    // Give any would-be loop several ticks to fire, then assert the
    // bogus id never reached the runs endpoint.
    await new Promise((r) => setTimeout(r, 50));
    expect(projectRuns).not.toHaveBeenCalledWith("ghost");
  });
});
