import { useLocation } from "react-router-dom";
import {
  useProjectSelection, type ProjectSelection,
} from "../context/ProjectSelectionContext";

/** Compatibility fallback for components rendered outside the provider
 *  (isolated tests). Pages mounted in the app always get live context. */
const FALLBACK: ProjectSelection = {
  projects: [], projectsLoaded: true, project: "",
  setProject: () => {}, runId: "", runs: [], runsLoaded: true,
  runsProject: "", chooseRun: () => {}, loadError: "",
};

/** Project + audit-run selectors. Hidden automatically inside a project
 *  workspace, where the shared project header owns selection instead. */
export function Selectors() {
  const sel = useSelection();
  const { pathname } = useLocation();
  if (pathname.startsWith("/projects/")) return null;
  const { projects, project, setProject, runId, runs, chooseRun,
          loadError } = sel;
  return (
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
}

/** Shared project/run selection. Inside the app this reads the
 *  ProjectSelectionProvider mounted by the app shell; the returned shape
 *  matches the historical hook so existing pages keep working. */
export function useSelection() {
  const ctx = useProjectSelection();
  const sel = ctx ?? FALLBACK;
  return { ...sel, Selectors };
}
