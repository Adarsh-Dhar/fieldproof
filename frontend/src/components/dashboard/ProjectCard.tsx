import StatusBadge from "../StatusBadge";
import type { DashboardProject } from "../../api/client";
import { formatDateTime, projectLocation, severityEntries }
  from "../../api/dashboardUtils";

export default function ProjectCard({ project, onOpen }: {
  project: DashboardProject;
  onOpen: (id: string) => void;
}) {
  const run = project.latest_run;
  const sev = run ? severityEntries(run.severity_counts) : [];
  return (
    <div className="card project-card" onClick={() => onOpen(project.id)}
         role="button" tabIndex={0}
         onKeyDown={(e) => e.key === "Enter" && onOpen(project.id)}>
      <div className="project-card-head">
        <strong>{project.name}</strong>
        {project.is_demo && <span className="badge demo-badge">DEMO</span>}
      </div>
      <div className="hint">{projectLocation(project)}</div>
      <div className="hint">
        {project.survey_type || "—"} · {project.jurisdiction || "—"} ·{" "}
        {project.data_classification}
      </div>
      {run ? (
        <div className="project-card-run">
          <div className="row" style={{ gap: 6 }}>
            <StatusBadge value={run.status} />
            {run.mode === "offline" && <span className="badge">offline</span>}
            {run.decision && <StatusBadge value={run.decision} />}
          </div>
          <div className="hint">
            Latest audit {formatDateTime(run.started_at)} ·{" "}
            {run.findings} finding{run.findings === 1 ? "" : "s"} ·{" "}
            {run.claims} claim{run.claims === 1 ? "" : "s"}
          </div>
          <div className="severity-mini">
            {sev.map((s) => s.count > 0 && (
              <span key={s.key} className={`sev sev-${s.key}`}>
                {s.count} {s.label}
              </span>
            ))}
            {sev.every((s) => s.count === 0) &&
              <span className="hint">No findings</span>}
          </div>
        </div>
      ) : (
        <div className="hint">No audits yet · {project.run_count} run
          {project.run_count === 1 ? "" : "s"}</div>
      )}
      <div className="project-card-foot">
        <button className="link" onClick={(e) => {
          e.stopPropagation(); onOpen(project.id);
        }}>Open project →</button>
      </div>
    </div>
  );
}
