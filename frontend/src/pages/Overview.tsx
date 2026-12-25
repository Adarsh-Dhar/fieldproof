import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, type DashboardData } from "../api/client";
import { useSelection } from "../api/selection";
import MetricCard from "../components/dashboard/MetricCard";
import ProjectCard from "../components/dashboard/ProjectCard";
import SeverityOverview from "../components/dashboard/SeverityOverview";
import RecentAuditActivity from "../components/dashboard/RecentAuditActivity";
import { isEmptyDashboard, metricCards, PROJECT_OPEN_ROUTE }
  from "../api/dashboardUtils";

export default function Overview() {
  const navigate = useNavigate();
  const { setProject } = useSelection();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await api.dashboard());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  function openProject(projectId: string) {
    setProject(projectId);
    navigate(PROJECT_OPEN_ROUTE);
  }

  return (
    <section>
      <div className="overview-head">
        <h1>Overview</h1>
        <button onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {loading && !data && <p className="hint">Loading dashboard…</p>}
      {data && isEmptyDashboard(data) && !error && (
        <div className="card">
          <p>No projects yet. Create a project or try the{" "}
            <a className="link" href="#/demo">guided demo</a> to see
            FieldProof in action.</p>
        </div>
      )}
      {data && !isEmptyDashboard(data) && (
        <>
          <div className="metric-grid">
            {metricCards(data).map((m) => (
              <MetricCard key={m.key} label={m.label} value={m.value} />
            ))}
          </div>
          <h2>Projects</h2>
          <div className="project-grid">
            {data.projects.map((p) => (
              <ProjectCard key={p.id} project={p} onOpen={openProject} />
            ))}
          </div>
          <SeverityOverview counts={data.summary.severity_counts} />
          <RecentAuditActivity runs={data.recent_runs} />
        </>
      )}
    </section>
  );
}
