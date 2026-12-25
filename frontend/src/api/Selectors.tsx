import { useLocation } from "react-router-dom";
import { useProjectSelection } from "../context/selectionContext";
import { FALLBACK } from "./selectionFallback";

/** Rendered inside a run selector's <label>: shows project then run.
 *  Must be placed inside ProjectSelectionProvider's subtree — the
 *  selectors themselves render <select> elements bound to context. */
export function Selectors() {
  const { project, projects, projectsLoaded, setProject,
          runId, runs, runsLoaded, runsProject, chooseRun, loadError }
    = useProjectSelection() ?? FALLBACK;
  const { pathname } = useLocation();
  const inProjects = pathname.startsWith("/projects");

  return (
    <span className="run-selector">
      <label>
        <span className="run-selector__label">Project</span>
        <select value={project}
                onChange={e => setProject(e.target.value)}
                disabled={!projectsLoaded || projects.length === 0}>
          {project && !projects.includes(project) &&
            <option value={project}>{project}</option>}
          {projects.map(p => <option key={p} value={p}>{p}</option>)}
          {projectsLoaded && projects.length === 0 &&
            <option value="">No projects</option>}
        </select>
      </label>
      <label>
        <span className="run-selector__label">Audit run</span>
        <select value={runId}
                onChange={e => chooseRun(e.target.value)}
                disabled={!inProjects || !runsLoaded || runs.length === 0}>
          {!inProjects && <option value="">— select project —</option>}
          {inProjects && !runsLoaded && runsProject !== project &&
            <option value="">Loading runs…</option>}
          {inProjects && runsLoaded && runsProject === project &&
            runs.length === 0 &&
            <option value="">No audit runs</option>}
          {/* Deep-linked runs not in the list (e.g. filtered or newest-
              first pagination) still appear so the select reflects state. */}
          {runId && !runs.some(r => r.api_run_id === runId ||
                                    r.run_id === runId) &&
            <option value={runId}>{runId}</option>}
          {runs.map(r => (
            <option key={r.api_run_id || r.run_id}
                    value={r.api_run_id || r.run_id}>
              {r.api_run_id || r.run_id} · {r.status}
              {r.created_at ? ` · ${r.created_at.slice(0, 10)}` : ""}
            </option>
          ))}
        </select>
      </label>
      {loadError &&
        <span className="run-selector__error" title={loadError}>!</span>}
    </span>
  );
}
