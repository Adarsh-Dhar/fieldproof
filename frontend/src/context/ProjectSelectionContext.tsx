import {
  useCallback, useEffect, useRef, useState,
  type ReactNode,
} from "react";
import { api, ApiError, type RunRef } from "../api/client";
import { SelectionContext, type ProjectSelection }
  from "./selectionContext";

const ls = (k: string) => localStorage.getItem(k) ?? "";
const setls = (k: string, v: string) => localStorage.setItem(k, v);

/** Shared selection of the active project and audit run (persisted).
 *  Mounted once inside the app shell so every page sees the same state. */
export function ProjectSelectionProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<string[]>([]);
  const [projectsLoaded, setProjectsLoaded] = useState(false);
  // project/runId start empty and are only restored from localStorage after
  // the backend confirms they still exist — otherwise every page fires
  // requests for stale ids and the console fills with 404s.
  const [project, setProjectState] = useState("");
  const [runId, setRunId] = useState("");
  const [runs, setRuns] = useState<RunRef[]>([]);
  const [runsLoaded, setRunsLoaded] = useState(true);
  const [runsProject, setRunsProject] = useState("");
  const [loadError, setLoadError] = useState("");
  // Mirrors runId synchronously so chooseRun() callers in child effects
  // (e.g. ProjectLayout applying a ?run= deep link) are visible to the
  // auto-select-latest effect in the same commit — otherwise the default
  // would overwrite an explicitly requested run.
  const runIdRef = useRef("");
  useEffect(() => { runIdRef.current = runId; }, [runId]);
  // Tracks the active project synchronously so an in-flight
  // projectRuns() response can tell whether it still belongs to the
  // selection — a slow earlier request must never overwrite a newer
  // project's runs.
  const projectRef = useRef("");
  useEffect(() => { projectRef.current = project; }, [project]);
  // Monotonic request id: the project guard alone cannot tell two
  // requests for the SAME project apart — A→B→A leaves the first A
  // request in flight, and it must not overwrite the newer A response.
  const reqSeq = useRef(0);

  const refreshProjects = useCallback(async () => {
    try {
      const ps = await api.listProjects();
      setProjects(ps);
      setLoadError("");
    } catch (e: any) {
      setLoadError(`Could not reach the API: ${e.message}`);
    } finally {
      setProjectsLoaded(true);
    }
  }, []);

  useEffect(() => {
    api.listProjects().then((ps) => {
      setProjects(ps);
      const cur = ls("fp_project");
      if (!cur) return;
      if (ps.includes(cur)) {
        setProjectState(cur);
      } else {
        // Persisted project is gone (backend reset, redeploy, rename).
        // Clear it everywhere so no page keeps calling its endpoints.
        setls("fp_project", "");
        setls("fp_run", "");
        setLoadError(
          "The previously selected project no longer exists. " +
          "Choose a project to continue.");
      }
    }).catch((e) => setLoadError(`Could not reach the API: ${e.message}`))
      .finally(() => setProjectsLoaded(true));
  }, []);

  const setProject = useCallback((p: string) => {
    setProjectState(p);
    setls("fp_project", p);
    setRunId("");
    setls("fp_run", "");
  }, []);

  const fetchRuns = useCallback(async (p: string) => {
    const req = ++reqSeq.current;
    if (!p) {
      setRuns([]); setRunsLoaded(true); setRunsProject(""); return;
    }
    if (!projectsLoaded) return;
    setRunsLoaded(false);
    setRunsProject("");
    try {
      const rs = await api.projectRuns(p);
      // Stale response — superseded by a newer request (even for the
      // same project after a switch away and back) or the user already
      // switched projects. Drop it entirely so runs/runsProject/runId
      // keep describing the active project's latest fetch only.
      if (req !== reqSeq.current || projectRef.current !== p) return;
      setRuns(rs);
      setRunsLoaded(true);
      setRunsProject(p);
      // A persisted run id can outlive the backend store (container reset,
      // new deployment). Restore it only if it's one of this project's runs —
      // otherwise every findings/actions call 404s forever. The live runId
      // is validated the same way so a stale selection can never survive
      // a project switch or a deleted run. runIdRef mirrors runId
      // synchronously (see above) so refreshRuns() sees the current
      // selection without re-subscribing this callback to runId.
      const valid = new Set(
        rs.flatMap((r) => [r.api_run_id, r.run_id].filter(Boolean) as string[]));
      const cur = runIdRef.current || ls("fp_run");
      if (cur && valid.has(cur)) {
        if (cur !== runIdRef.current) {
          runIdRef.current = cur; setRunId(cur); setls("fp_run", cur);
        }
      } else {
        runIdRef.current = ""; setRunId(""); setls("fp_run", "");
      }
    } catch (e: any) {
      if (req !== reqSeq.current || projectRef.current !== p) return;
      setRunsLoaded(true);
      if (e instanceof ApiError && e.status === 404) {
        setProject("");
        setLoadError(
          "That project is no longer available on the server. " +
          "Choose another project.");
        return;
      }
      setLoadError(`Could not load runs: ${e.message}`);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectsLoaded, setProject]);

  useEffect(() => {
    void fetchRuns(project);
  }, [project, fetchRuns]);

  const refreshRuns = useCallback(async () => {
    await fetchRuns(project);
  }, [fetchRuns, project]);

  const chooseRun = useCallback((id: string) => {
    runIdRef.current = id;
    setRunId(id); setls("fp_run", id);
  }, []);

  // default to the latest run of the project — but never over an
  // explicit selection made earlier in the same commit (deep links).
  useEffect(() => {
    // runsProject must match too — otherwise the previous project's
    // still-loaded list could auto-select a run that isn't the new
    // project's latest.
    if (project && runsLoaded && runsProject === project &&
        runs.length && !runIdRef.current)
      chooseRun(runs[runs.length - 1].api_run_id);
  }, [runs, runsLoaded, runsProject, project]); // eslint-disable-line

  const value: ProjectSelection = {
    projects, projectsLoaded, project, setProject,
    runId, runs, runsLoaded, runsProject, chooseRun, refreshRuns,
    refreshProjects, loadError,
  };
  return (
    <SelectionContext.Provider value={value}>
      {children}
    </SelectionContext.Provider>
  );
}

export type { ProjectSelection } from "./selectionContext";
