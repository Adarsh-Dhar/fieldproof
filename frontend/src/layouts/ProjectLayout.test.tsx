import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter, Route, Routes, useLocation,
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
  return (
    <div>
      <span data-testid="run">{sel.runId}</span>
      <span data-testid="search">{loc.search}</span>
      <span data-testid="pathname">{loc.pathname}</span>
      <span data-testid="runs-loaded">{String(sel.runsLoaded)}</span>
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
});
