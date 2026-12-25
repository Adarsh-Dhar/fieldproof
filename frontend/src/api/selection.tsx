import { useCallback, useEffect, useState } from "react";
import { api, ApiError, RunRef } from "./client";

const ls = (k: string) => localStorage.getItem(k) ?? "";
const setls = (k: string, v: string) => localStorage.setItem(k, v);

/** Shared selection of the active project and audit run (persisted). */
export function useSelection() {
  const [projects, setProjects] = useState<string[]>([]);
  const [projectsLoaded, setProjectsLoaded] = useState(false);
  // project/runId start empty and are only restored from localStorage after
  // the backend confirms they still exist — otherwise every page fires
  // requests for stale ids and the console fills with 404s.
  const [project, setProjectState] = useState("");
  const [runId, setRunId] = useState("");
  const [runs, setRuns] = useState<RunRef[]>([]);
  const [loadError, setLoadError] = useState("");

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

  useEffect(() => {
    if (!project) { setRuns([]); return; }
    if (!projectsLoaded) return;
    api.projectRuns(project).then((rs) => {
      setRuns(rs);
      // A persisted run id can outlive the backend store (container reset,
      // new deployment). Restore it only if it's one of this project's runs —
      // otherwise every findings/actions call 404s forever.
      const valid = new Set(
        rs.flatMap((r) => [r.api_run_id, r.run_id].filter(Boolean) as string[]));
      const cur = ls("fp_run");
      if (cur && valid.has(cur)) {
        setRunId(cur);
      } else {
        setRunId("");
        setls("fp_run", "");
      }
    }).catch((e) => {
      if (e instanceof ApiError && e.status === 404) {
        setProject("");
        setLoadError(
          "That project is no longer available on the server. " +
          "Choose another project.");
        return;
      }
      setLoadError(`Could not load runs: ${e.message}`);
    });
  }, [project, projectsLoaded, setProject]);

  const chooseRun = useCallback((id: string) => {
    setRunId(id); setls("fp_run", id);
  }, []);

  // default to the latest run of the project
  useEffect(() => {
    if (project && runs.length && !runId)
      chooseRun(runs[runs.length - 1].api_run_id);
  }, [runs, project]); // eslint-disable-line

  const Selectors = () => (
    <div className="selectors">
      {loadError && <p className="error">{loadError}</p>}
      <label>Project
        <select value={project} onChange={(e) => setProject(e.target.value)}>
          <option value="">— choose —</option>
          {projects.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <label>Audit run
        <select value={runId} onChange={(e) => chooseRun(e.target.value)} disabled={!runs.length}>
          <option value="">— choose —</option>
          {runs.map((r) => (
            <option key={r.api_run_id} value={r.api_run_id}>
              {r.run_id || r.api_run_id}
              {r.run_id && r.run_id !== r.api_run_id ? ` (job ${r.api_run_id})` : ""}
              {" — "}{r.status}
            </option>
          ))}
        </select>
      </label>
    </div>
  );

  return { projects, projectsLoaded, project, setProject, runId, runs,
           chooseRun, Selectors };
}
