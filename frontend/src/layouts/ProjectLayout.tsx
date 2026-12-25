import { useEffect } from "react";
import { Link, Outlet, useParams, useSearchParams } from "react-router-dom";
import { useSelection } from "../api/selection";
import ProjectHeader from "../components/project/ProjectHeader";
import ProjectNavigation from "../components/project/ProjectNavigation";
import SectionTabs from "../components/project/SectionTabs";
import WorkflowStepper from "../components/project/WorkflowStepper";
import Card from "../components/ui/Card";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import Button from "../components/ui/Button";

/** Project workspace shell: the URL's :projectId is authoritative — the
 *  shared selection context is synced to it so every page, selector and
 *  API call agrees on the active project and audit run. */
export default function ProjectLayout() {
  const { projectId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const { projects, projectsLoaded, project, setProject,
          runId, chooseRun, loadError } = useSelection();
  const runParam = searchParams.get("run") ?? "";

  useEffect(() => {
    if (projectId && project !== projectId) setProject(projectId);
  }, [projectId, project, setProject]);

  // Deep links carry ?run=<api_run_id> — honour it once per value so the
  // run selector and every run-scoped page land on the same audit.
  useEffect(() => {
    if (runParam && runParam !== runId) chooseRun(runParam);
  }, [runParam]); // eslint-disable-line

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
