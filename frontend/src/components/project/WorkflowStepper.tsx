import { Link, useLocation, useParams } from "react-router-dom";
import { useSelection } from "../../api/selection";
import { useProjectMeta } from "./useProjectMeta";
import { api } from "../../api/client";
import { useEffect, useState } from "react";
import type { ProjectReadiness } from "../../api/client";

const STEPS = [
  { key: "evidence", label: "Evidence", to: "evidence/files" },
  { key: "audit", label: "Audit", to: "audit/summary" },
  { key: "review", label: "Review", to: "review/queue" },
  { key: "reports", label: "Reports", to: "reports" },
] as const;

/** Audit lifecycle strip: where the project is in the workflow and the
 *  recommended next action, derived from live readiness/run data. */
export default function WorkflowStepper() {
  const { projectId = "" } = useParams();
  const { pathname } = useLocation();
  const { project, runId, runs } = useSelection();
  const id = project || projectId;
  const { meta } = useProjectMeta(id);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);

  useEffect(() => {
    setReadiness(null);
    if (!id) return;
    api.readiness(id).then(setReadiness).catch(() => setReadiness(null));
  }, [id]);

  const section = pathname.match(/^\/projects\/[^/]+\/([^/]+)/)?.[1] ?? "";
  const activeIdx = STEPS.findIndex((s) => s.key === section);

  // Next-action heuristic from real state only.
  let nextLabel = "";
  let nextTo = "";
  const latest = runs[runs.length - 1];
  if (!runs.length) {
    nextLabel = "Upload evidence"; nextTo = "evidence/files";
  } else if (readiness?.status === "blocked") {
    nextLabel = "Resolve evidence blockers"; nextTo = "evidence/quality";
  } else if (latest?.status === "awaiting_approval") {
    nextLabel = "Review audit findings"; nextTo = "review/queue";
  } else if (latest && !latest.status.includes("finish")) {
    nextLabel = "Audit in progress"; nextTo = "audit/summary";
  } else {
    nextLabel = "Open reports"; nextTo = "reports";
  }

  return (
    <div className="workflow">
      <ol className="workflow-steps">
        {STEPS.map((s, i) => (
          <li key={s.key}
              className={i === activeIdx ? "current"
                : i < activeIdx ? "done" : ""}>
            <Link to={`/projects/${encodeURIComponent(id)}/${s.to}`}>
              {s.label}
            </Link>
          </li>
        ))}
      </ol>
      <div className="workflow-next">
        <span className="hint">Next step</span>
        <Link to={`/projects/${encodeURIComponent(id)}/${nextTo}`}
              className="workflow-next-link">
          {nextLabel}
        </Link>
        {readiness && (
          <span className={`badge readiness-${readiness.status}`}>
            {readiness.status.replace(/_/g, " ")}
          </span>
        )}
      </div>
    </div>
  );
}
