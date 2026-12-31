import { useEffect, useRef } from "react";
import { Link, Outlet, useParams, useSearchParams } from "react-router-dom";
import { useSelection } from "../api/selection";
import ProjectHeader from "../components/project/ProjectHeader";
import ProjectNavigation from "../components/project/ProjectNavigation";
import SectionTabs from "../components/project/SectionTabs";
import WorkflowStepper from "../components/project/WorkflowStepper";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import Button from "../components/ui/Button";

/** Project workspace shell: the URL's :projectId and ?run= param are
 *  authoritative — the shared selection context is synced to them so
 *  every page, selector and API call agrees on the active project and
 *  audit run. Pages never choose runs themselves. */
export default function ProjectLayout() {
  const { projectId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const { projects, projectsLoaded, project, setProject,
          runId, runs, runsLoaded, runsProject, chooseRun, loadError,
          refreshProjects } = useSelection();
  const runParam = searchParams.get("run") ?? "";
  // Keyed by project AND param: two projects can legitimately carry the
  // same ?run= value while meaning different runs, so each project must
  // validate the deep link against its own run list.
  const appliedRunParam = useRef("");
  const appliedKey = `${projectId}:${runParam}`;
  // The project list is fetched once at startup — a project created
  // afterwards (for example, after New project) is missing until refetched.
  // Retry the directory once per unknown id before declaring 404.
  const retriedProject = useRef("");
  useEffect(() => {
    if (!projectsLoaded || projects.includes(projectId)) return;
    if (retriedProject.current === projectId) return;
    retriedProject.current = projectId;
    refreshProjects();
  }, [projectsLoaded, projects, projectId, refreshProjects]);

  useEffect(() => {
    // Only sync ids that exist in the project directory. An unknown
    // :projectId (stale link, deleted project, run id in the project
    // slot) must not enter the selection — fetchRuns() would 404 and
    // clear it, this effect would restore it, and the pair would loop
    // projectRuns requests as fast as the API answers.
    if (projectId && projectsLoaded && projects.includes(projectId) &&
        project !== projectId) setProject(projectId);
  }, [projectId, project, setProject, projectsLoaded, projects]);

  // Deep links carry ?run=<api_run_id|run_id> — validate it against the
  // newly loaded project's runs, canonicalise to api_run_id, and strip
  // it when it does not belong to this project. Each distinct param
  // value is applied once so programmatic chooseRun() calls (e.g. after
  // starting a run) are never overridden by a stale URL.
  useEffect(() => {
    // runsProject guards the window where runsLoaded is stale-true but
    // the new project's run list has not arrived yet — without it a deep
    // link would be judged against an empty list and stripped.
    if (!runsLoaded || runsProject !== projectId || project !== projectId)
      return;
    if (appliedRunParam.current === appliedKey) return;
    appliedRunParam.current = appliedKey;
    if (!runParam) {
      // The run param was explicitly cleared — drop the selection; the
      // context falls back to the latest valid run once available.
      if (runId) chooseRun("");
      return;
    }

    const match = runs.find((r) =>
      r.api_run_id === runParam || r.run_id === runParam);
    if (!match) {
      const next = new URLSearchParams(searchParams);
      next.delete("run");
      setSearchParams(next, { replace: true });
      // The param is now gone — mark the cleared state applied for this
      // project so the resulting "" transition does not wipe the
      // fallback selection below.
      appliedRunParam.current = `${projectId}:`;
      // Fall back to the latest valid run (or none when the project has
      // no runs yet).
      const latest = runs.length ? runs[runs.length - 1].api_run_id : "";
      if (runId !== latest) chooseRun(latest);
      return;
    }
    const canonical = match.api_run_id || match.run_id;
    if (runParam !== canonical) {
      const next = new URLSearchParams(searchParams);
      next.set("run", canonical);
      setSearchParams(next, { replace: true });
    }
    if (runId !== canonical) chooseRun(canonical);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runsLoaded, runsProject, runs, runParam, runId, project, projectId]);

  if (!projectsLoaded) {
    return <LoadingState label="Loading project…" />;
  }
  if (projectsLoaded && !projects.includes(projectId)) {
    return (
      <EmptyState
        title={loadError ? "Could not load projects" : "Project not found"}
        message={loadError ||
          `No project named "${projectId}" exists on this server.`}>
        <Link to="/projects"><Button variant="secondary">All projects</Button></Link>
      </EmptyState>
    );
  }
  if (project !== projectId) {
    return loadError
      ? <EmptyState title="Could not open project" message={loadError}>
          <Link to="/projects"><Button variant="secondary">All projects</Button></Link>
        </EmptyState>
      : <LoadingState label="Opening project…" />;
  }

  return (
    <div className="project-workspace">
      <ProjectHeader projectId={projectId} />
      <ProjectNavigation />
      <WorkflowStepper />
      <SectionTabs />
      <Outlet />
    </div>
  );
}
