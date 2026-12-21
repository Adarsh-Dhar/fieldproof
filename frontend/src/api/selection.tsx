import { useCallback, useEffect, useState } from "react";
import { api, RunRef } from "./client";

const ls = (k: string) => localStorage.getItem(k) ?? "";
const setls = (k: string, v: string) => localStorage.setItem(k, v);

/** Shared selection of the active project and audit run (persisted). */
export function useSelection() {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState(ls("fp_project"));
  const [runId, setRunId] = useState(ls("fp_run"));
  const [runs, setRuns] = useState<RunRef[]>([]);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    api.listProjects().then(setProjects)
      .catch((e) => setLoadError(`Could not reach the API: ${e.message}`));
  }, []);

  useEffect(() => {
    setls("fp_project", project);
    if (!project) { setRuns([]); return; }
    api.projectRuns(project).then((rs) => {
      setRuns(rs);
      // A persisted run id can outlive the backend store (container reset,
      // new deployment). Drop it if it isn't one of this project's runs —
      // otherwise every findings/actions call 404s forever.
      const valid = new Set(
        rs.flatMap((r) => [r.api_run_id, r.run_id].filter(Boolean) as string[]));
      const cur = ls("fp_run");
      if (cur && !valid.has(cur)) {
        setRunId("");
        setls("fp_run", "");
      }
    }).catch((e) => setLoadError(`Could not load runs: ${e.message}`));
  }, [project]);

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
        <select value={project} onChange={(e) => { setProject(e.target.value); setRunId(""); setls("fp_run", ""); }}>
          <option value="">— choose —</option>
          {projects.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <label>Audit run
        <select value={runId} onChange={(e) => chooseRun(e.target.value)} disabled={!runs.length}>
          <option value="">— choose —</option>
          {runs.map((r) => (
            <option key={r.api_run_id} value={r.api_run_id}>
              {r.api_run_id} — {r.status}
            </option>
          ))}
        </select>
      </label>
    </div>
  );

  return { projects, project, setProject, runId, runs, chooseRun, Selectors };
}
