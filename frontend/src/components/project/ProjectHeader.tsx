import { useSelection } from "../../api/selection";
import ProjectSwitcher from "./ProjectSwitcher";
import AuditRunSelector from "./AuditRunSelector";
import { useProjectMeta } from "./useProjectMeta";
import Badge from "../ui/Badge";

function fmtCoord(n?: number | null) {
  return n == null ? null : n.toFixed(4);
}

/** Project identity block: name, location, classification and the
 *  project/run selectors shared by every workspace page. */
export default function ProjectHeader({ projectId }: { projectId: string }) {
  const { project } = useSelection();
  const { meta } = useProjectMeta(projectId);
  const id = project || projectId;
  const location = [
    meta?.jurisdiction,
    fmtCoord(meta?.lat) != null && fmtCoord(meta?.lon) != null
      ? `${fmtCoord(meta?.lat)}, ${fmtCoord(meta?.lon)}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="project-header">
      <div className="project-header-main">
        <div className="project-header-title">
          <h1>{meta?.name || id}</h1>
          {meta?.is_demo && <Badge tone="accent">Demo</Badge>}
          {meta?.data_classification === "synthetic" &&
            <Badge tone="warning">Synthetic data</Badge>}
        </div>
        <p className="project-header-meta">
          {location || "Location not recorded"}
          {meta?.survey_type ? ` · ${meta.survey_type}` : ""}
          {meta?.data_classification
            ? ` · ${meta.data_classification}` : ""}
        </p>
      </div>
      <div className="project-header-controls">
        <ProjectSwitcher />
        <AuditRunSelector />
      </div>
    </div>
  );
}
