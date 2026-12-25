import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter, Route, Routes, useLocation,
} from "react-router-dom";
import { ProjectSelectionProvider } from "../context/ProjectSelectionContext";
import { useSelection } from "../api/selection";
import ProjectLayout from "../layouts/ProjectLayout";
import AuditExecution from "./AuditExecution";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

const listProjects = vi.fn();
const projectRuns = vi.fn();
const readiness = vi.fn();
const runStatus = vi.fn();
const startRun = vi.fn();
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      listProjects: (...a: any[]) => listProjects(...a),
      projectRuns: (...a: any[]) => projectRuns(...a),
      readiness: (...a: any[]) => readiness(...a),
      runStatus: (...a: any[]) => runStatus(...a),
      startRun: (...a: any[]) => startRun(...a),
    },
  };
});

const RUN_1 = { api_run_id: "run-1", run_id: "r1", status: "completed" };
const RUN_2 = { api_run_id: "run-2", run_id: "r2", status: "running" };

function Probe() {
  const sel = useSelection();
  const loc = useLocation();
  return (
    <div>
      <span data-testid="run">{sel.runId}</span>
      <span data-testid="search">{loc.search}</span>
      <span data-testid="pathname">{loc.pathname}</span>
    </div>
  );
}

function renderAt(entry: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <ProjectSelectionProvider>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectLayout />}>
            <Route path="audit/summary" element={<AuditExecution />} />
            <Route path="reports" element={<Probe />} />
          </Route>
        </Routes>
        <Probe />
      </ProjectSelectionProvider>
    </MemoryRouter>);
}

describe("AuditExecution run synchronisation", () => {
  // The run list the backend would return; tests mutate it to simulate
  // a new run appearing after startRun resolves.
  let runList: any[];

  beforeEach(() => {
    store.clear();
    runList = [RUN_1];
    listProjects.mockReset().mockResolvedValue(["p1", "p2"]);
    projectRuns.mockReset().mockImplementation(async () => runList);
    readiness.mockReset().mockResolvedValue({
      status: "ready",
      manifest_sha256: "sha-1",
      summary: { warnings: 0, blockers: 0 },
    });
    runStatus.mockReset().mockResolvedValue({
      api_run_id: "run-1", run_id: "r1", finished: true, offline: false,
      claims: 0, findings: 0,
    });
    startRun.mockReset().mockResolvedValue({ run_id: "run-2" });
  });

  it("starting an audit selects the new run, refreshes the run list, " +
     "updates ?run= and clears previous-run filters", async () => {
    renderAt("/projects/p1/audit/summary?run=run-1&finding=F-1&severity=high");
    await waitFor(() =>
      expect(screen.getAllByTestId("run")[0]!.textContent).toBe("run-1"));
    expect(projectRuns).toHaveBeenCalledTimes(1);

    // The new run exists on the server by the time refreshRuns fires.
    runList = [RUN_1, RUN_2];
    await userEvent.click(screen.getByText("Start audit"));

    await waitFor(() =>
      expect(screen.getAllByTestId("run")[0]!.textContent).toBe("run-2"));
    expect(startRun).toHaveBeenCalledWith("p1", false, undefined);
    // The shared run list was refreshed so selectors and deep-link
    // validation see run-2.
    expect(projectRuns).toHaveBeenCalledTimes(2);
    const search = screen.getAllByTestId("search")[0]!.textContent ?? "";
    expect(search).toContain("run=run-2");
    expect(search).not.toContain("finding=");
    expect(search).not.toContain("severity=");
    expect(store.get("fp_run")).toBe("run-2");
  });

  it("a browser refresh on the new run's URL restores the selection",
     async () => {
    // Simulates reloading after the audit started: localStorage still
    // holds the project/run and the URL carries ?run=run-2.
    store.set("fp_project", "p1");
    store.set("fp_run", "run-2");
    runList = [RUN_1, RUN_2];
    renderAt("/projects/p1/audit/summary?run=run-2");
    await waitFor(() =>
      expect(screen.getAllByTestId("run")[0]!.textContent).toBe("run-2"));
    const search = screen.getAllByTestId("search")[0]!.textContent ?? "";
    expect(search).toContain("run=run-2");
  });
});
