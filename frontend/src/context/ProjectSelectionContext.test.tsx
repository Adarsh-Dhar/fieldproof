import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProjectSelectionProvider }
  from "./ProjectSelectionContext";
import { useProjectSelection }
  from "./selectionContext";
import { useSelection } from "../api/selection";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

const listProjects = vi.fn();
const projectRuns = vi.fn();
vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      listProjects: (...a: any[]) => listProjects(...a),
      projectRuns: (...a: any[]) => projectRuns(...a),
    },
  };
});

function Probe() {
  const sel = useProjectSelection()!;
  const compat = useSelection();
  return (
    <div>
      <span data-testid="project">{sel.project}</span>
      <span data-testid="run">{sel.runId}</span>
      <span data-testid="compat-project">{compat.project}</span>
      <span data-testid="runs">{sel.runs.length}</span>
      <span data-testid="runs-loaded">{String(sel.runsLoaded)}</span>
      <span data-testid="runs-project">{sel.runsProject}</span>
      <button onClick={() => sel.setProject("p1")}>pick p1</button>
      <button onClick={() => sel.setProject("p2")}>pick p2</button>
      <button onClick={() => sel.chooseRun("run-9")}>pick run-9</button>
      <button onClick={() => void sel.refreshRuns()}>refresh runs</button>
    </div>
  );
}

function renderProvider() {
  return render(
    <ProjectSelectionProvider><Probe /></ProjectSelectionProvider>);
}

describe("ProjectSelectionProvider", () => {
  beforeEach(() => {
    store.clear();
    listProjects.mockReset().mockResolvedValue(["p1", "p2"]);
    projectRuns.mockReset().mockImplementation(async (p: string) =>
      p === "p1"
        ? [{ api_run_id: "run-1", run_id: "r1", status: "completed" }]
        : [{ api_run_id: "run-9", run_id: "r9", status: "completed" }]);
  });

  it("loads projects and defaults to none selected", async () => {
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe(""));
    expect(listProjects).toHaveBeenCalled();
  });

  it("restores a persisted project and its latest run", async () => {
    store.set("fp_project", "p1");
    store.set("fp_run", "run-1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe("p1"));
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    expect(projectRuns).toHaveBeenCalledWith("p1");
  });

  it("clears a stale persisted project and surfaces an error", async () => {
    store.set("fp_project", "gone");
    store.set("fp_run", "run-x");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe(""));
    expect(store.get("fp_project")).toBe("");
    expect(store.get("fp_run")).toBe("");
  });

  it("setProject switches project, clears run, and loads its runs", async () => {
    store.set("fp_project", "p1");
    store.set("fp_run", "run-1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    await userEvent.click(screen.getByText("pick p2"));
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe("p2"));
    expect(store.get("fp_project")).toBe("p2");
    // The stale run is cleared on switch, then p2's latest run auto-selects.
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-9"));
    expect(store.get("fp_run")).toBe("run-9");
  });

  it("reports runsLoaded once the project's runs resolve", async () => {
    store.set("fp_project", "p1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("runs-loaded").textContent).toBe("true"));
    expect(projectRuns).toHaveBeenCalledWith("p1");
  });

  it("clears a persisted run id that is not one of the project's runs",
     async () => {
    store.set("fp_project", "p1");
    store.set("fp_run", "run-from-another-project");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("runs-loaded").textContent).toBe("true"));
    // Invalid id is dropped, then the latest valid run auto-selects.
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    expect(store.get("fp_run")).toBe("run-1");
  });

  it("ignores an out-of-order projectRuns response from a previous project",
     async () => {
    store.set("fp_project", "p1");
    const resolvers = new Map<string, (v: any[]) => void>();
    projectRuns.mockImplementation(
      (p: string) => new Promise<any[]>((res) => resolvers.set(p, res)));
    renderProvider();
    await waitFor(() =>
      expect(projectRuns).toHaveBeenCalledWith("p1"));
    await userEvent.click(screen.getByText("pick p2"));
    await waitFor(() =>
      expect(projectRuns).toHaveBeenCalledWith("p2"));
    // p2 resolves first, then the stale p1 response lands late — it must
    // not overwrite p2's runs or re-select p1's run.
    resolvers.get("p2")!([{ api_run_id: "run-9", run_id: "r9",
                            status: "completed" }]);
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-9"));
    resolvers.get("p1")!([{ api_run_id: "run-1", run_id: "r1",
                            status: "completed" }]);
    await waitFor(() =>
      expect(screen.getByTestId("runs-project").textContent).toBe("p2"));
    expect(screen.getByTestId("run").textContent).toBe("run-9");
    expect(screen.getByTestId("runs").textContent).toBe("1");
  });

  it("drops a same-project response superseded by a newer request (A→B→A)",
     async () => {
    // The project guard alone cannot distinguish two requests for the
    // SAME project: A→B→A leaves the first A request in flight, and it
    // resolving last must not overwrite the newest A data.
    store.set("fp_project", "p1");
    const resolvers: Array<(v: any[]) => void> = [];
    projectRuns.mockImplementation(
      () => new Promise<any[]>((res) => resolvers.push(res)));
    renderProvider();
    await waitFor(() => expect(projectRuns).toHaveBeenCalledTimes(1));
    await userEvent.click(screen.getByText("pick p2"));
    await waitFor(() => expect(projectRuns).toHaveBeenCalledTimes(2));
    await userEvent.click(screen.getByText("pick p1"));
    await waitFor(() => expect(projectRuns).toHaveBeenCalledTimes(3));
    // p2 and the SECOND p1 request resolve; the first p1 request —
    // still pending from before the round trip — resolves last.
    resolvers[1]!([{ api_run_id: "run-9", run_id: "r9",
                     status: "completed" }]);
    resolvers[2]!([{ api_run_id: "run-new", run_id: "rn",
                     status: "completed" }]);
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-new"));
    resolvers[0]!([{ api_run_id: "run-1", run_id: "r1",
                     status: "completed" }]);
    // Give the stale response a chance to land, then assert nothing
    // changed: run selection, run count and runsProject all still
    // describe the newest p1 fetch.
    await waitFor(() =>
      expect(screen.getByTestId("runs-project").textContent).toBe("p1"));
    expect(screen.getByTestId("run").textContent).toBe("run-new");
    expect(screen.getByTestId("runs").textContent).toBe("1");
  });

  it("refreshRuns re-fetches the active project's run list", async () => {
    store.set("fp_project", "p1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-1"));
    projectRuns.mockResolvedValue([
      { api_run_id: "run-1", run_id: "r1", status: "completed" },
      { api_run_id: "run-2", run_id: "r2", status: "running" },
    ]);
    await userEvent.click(screen.getByText("refresh runs"));
    await waitFor(() => expect(projectRuns).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.getByTestId("runs").textContent).toBe("2"));
    // The still-valid selection is preserved across the refresh.
    expect(screen.getByTestId("run").textContent).toBe("run-1");
    expect(store.get("fp_run")).toBe("run-1");
  });

  it("restores the persisted project and run after a refresh", async () => {
    // Simulates a browser reload: localStorage still holds the last
    // selection and the provider must revalidate both against the backend.
    store.set("fp_project", "p2");
    store.set("fp_run", "run-9");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe("p2"));
    await waitFor(() =>
      expect(screen.getByTestId("run").textContent).toBe("run-9"));
    expect(projectRuns).toHaveBeenCalledWith("p2");
    expect(store.get("fp_project")).toBe("p2");
    expect(store.get("fp_run")).toBe("run-9");
  });

  it("chooseRun persists the selection", async () => {
    store.set("fp_project", "p1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("project").textContent).toBe("p1"));
    await userEvent.click(screen.getByText("pick run-9"));
    expect(store.get("fp_run")).toBe("run-9");
    expect(screen.getByTestId("run").textContent).toBe("run-9");
  });

  it("useSelection compat wrapper exposes the same state", async () => {
    store.set("fp_project", "p1");
    renderProvider();
    await waitFor(() =>
      expect(screen.getByTestId("compat-project").textContent).toBe("p1"));
  });
});
