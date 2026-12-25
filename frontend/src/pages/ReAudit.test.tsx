import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter, Route, Routes, useLocation,
} from "react-router-dom";
import { ProjectSelectionProvider } from "../context/ProjectSelectionContext";
import { useSelection } from "../api/selection";
import ProjectLayout from "../layouts/ProjectLayout";
import ReAudit from "./ReAudit";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

const listProjects = vi.fn();
const projectRuns = vi.fn();
const readiness = vi.fn();
const reaudit = vi.fn();
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      listProjects: (...a: any[]) => listProjects(...a),
      projectRuns: (...a: any[]) => projectRuns(...a),
      readiness: (...a: any[]) => readiness(...a),
      reaudit: (...a: any[]) => reaudit(...a),
    },
  };
});

const RUN_1 = { api_run_id: "run-1", run_id: "r1", status: "completed" };
const RUN_3 = { api_run_id: "run-3", run_id: "r3", status: "running" };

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
            <Route path="review/reaudit" element={<ReAudit />} />
            <Route path="reports" element={<Probe />} />
          </Route>
        </Routes>
        <Probe />
      </ProjectSelectionProvider>
    </MemoryRouter>);
}

describe("ReAudit run synchronisation", () => {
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
    reaudit.mockReset().mockResolvedValue({ run_id: "run-3" });
  });

  it("re-auditing refreshes the run list, selects the new run and " +
     "navigates straight to the project's Reports route with ?run=",
     async () => {
    renderAt("/projects/p1/review/reaudit?run=run-1");
    await waitFor(() =>
      expect(screen.getAllByTestId("run")[0]!.textContent).toBe("run-1"));
    expect(projectRuns).toHaveBeenCalledTimes(1);

    runList = [RUN_1, RUN_3];
    await userEvent.click(screen.getByText("Start re-audit"));

    // Direct navigation to the project Reports route — not the legacy
    // /report redirect — carrying the new run id.
    await waitFor(() =>
      expect(screen.getAllByTestId("pathname")[0]!.textContent)
        .toBe("/projects/p1/reports"));
    const search = screen.getAllByTestId("search")[0]!.textContent ?? "";
    expect(search).toContain("run=run-3");
    expect(reaudit).toHaveBeenCalledWith("run-1", false, undefined);
    expect(projectRuns).toHaveBeenCalledTimes(2);
    await waitFor(() =>
      expect(screen.getAllByTestId("run")[0]!.textContent).toBe("run-3"));
    expect(store.get("fp_run")).toBe("run-3");
  });
});
