import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api, ApiError,
  type ClaimVerdictType, type DashboardData, type DashboardRun,
} from "../api/client";
import { useSelection } from "../api/selection";
import MetricCard from "../components/dashboard/MetricCard";
import ProjectCard from "../components/dashboard/ProjectCard";
import SeverityOverview from "../components/dashboard/SeverityOverview";
import ClaimVerdictOverview from "../components/dashboard/ClaimVerdictOverview";
import RecentAuditActivity from "../components/dashboard/RecentAuditActivity";
import { isEmptyDashboard, metricCards, PROJECT_OPEN_ROUTE }
  from "../api/dashboardUtils";

export default function Overview() {
  const navigate = useNavigate();
  const { setProject, chooseRun } = useSelection();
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

  // Dashboard totals span multiple projects: a click opens the most
  // relevant project/run rather than pretending one page holds the
  // cross-project total. Selectors stay available for switching.
  function openRun(projectId: string, apiRunId: string, route: string) {
    setProject(projectId);
    chooseRun(apiRunId);
    navigate(route);
  }

  function openProject(projectId: string) {
    setProject(projectId);
    navigate(PROJECT_OPEN_ROUTE);
  }

  /** First recent run matching `pred`, or null. */
  function findRun(pred: (r: DashboardRun) => boolean) {
    return (data?.recent_runs ?? []).find(pred) ?? null;
  }

  function metricClick(key: string) {
    if (!data) return;
    switch (key) {
      case "projects":
      case "completed_audits":
        navigate("/projects");
        return;
      case "awaiting_approval": {
        const r = findRun((x) => x.status === "awaiting_approval");
        if (r?.project) openRun(r.project, r.api_run_id, "/approval");
        else navigate("/approval");
        return;
      }
      case "latest_findings": {
        const r = findRun((x) => (x.findings ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "/findings");
        else navigate("/findings");
        return;
      }
      case "pending_reviews": {
        const r = findRun((x) => (x.pending_reviews ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "/workbench");
        else navigate("/workbench");
        return;
      }
      case "open_evidence_requests": {
        const r = findRun((x) => (x.open_evidence_requests ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "/workbench");
        else navigate("/workbench");
        return;
      }
      case "pending_reaudits": {
        const p = data.pending_reaudit_projects?.[0];
        if (p) openRun(p.project, p.api_run_id, "/reaudit");
        else navigate("/reaudit");
        return;
      }
      default:
        navigate("/projects");
    }
  }

  function openSeverity(severity: string) {
    // Open the most relevant project's findings filtered by severity.
    const p = data?.projects.find((x) =>
      (x.latest_run?.severity_counts?.[severity] ?? 0) > 0);
    if (p?.latest_run) {
      openRun(p.id, p.latest_run.api_run_id,
              `/findings?severity=${encodeURIComponent(severity)}`);
    } else {
      navigate(`/findings?severity=${encodeURIComponent(severity)}`);
    }
  }

  function openVerdict(verdict: ClaimVerdictType) {
    const p = data?.projects.find((x) =>
      (x.latest_run?.verdict_counts?.[verdict] ?? 0) > 0);
    if (p?.latest_run) {
      openRun(p.id, p.latest_run.api_run_id, "/claims");
    } else {
      navigate("/claims");
    }
  }

  function openRemediation() {
    const p = data?.projects.find((x) =>
      (x.latest_run?.action_counts?.total ?? 0) > 0);
    if (p?.latest_run) {
      openRun(p.id, p.latest_run.api_run_id, "/compare");
    } else {
      navigate("/compare");
    }
  }

  const remediation = data?.summary.remediation_counts;
  const approved = data?.latest_approved_report ?? null;
  const pendingReaudits = data?.pending_reaudit_projects ?? [];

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
              <MetricCard key={m.key} label={m.label} value={m.value}
                          onClick={() => metricClick(m.key)} />
            ))}
          </div>
          <h2>Projects</h2>
          <div className="project-grid">
            {data.projects.map((p) => (
              <ProjectCard key={p.id} project={p} onOpen={openProject} />
            ))}
          </div>
          <SeverityOverview counts={data.summary.severity_counts}
                            onSelect={openSeverity} />
          <ClaimVerdictOverview
            counts={data.summary.claim_verdict_counts}
            onSelect={openVerdict} />
          {remediation && remediation.total > 0 && (
            <div className="card dashboard-click"
                 role="button" tabIndex={0}
                 onClick={openRemediation}
                 onKeyDown={(e) => {
                   if (e.key === "Enter" || e.key === " ") {
                     e.preventDefault(); openRemediation();
                   }
                 }}
                 aria-label={`Open remediation tracking: ${remediation.total}`}>
              <h2>Remediation tracking</h2>
              <p className="hint">Human-recorded progress on suggested
                actions — not verified outcomes. Re-audit comparisons
                determine whether findings actually resolved.</p>
              <p>
                {remediation.total} action(s):{" "}
                {remediation.proposed} proposed,{" "}
                {remediation.in_progress} in progress,{" "}
                {remediation.awaiting_reaudit} awaiting re-audit
              </p>
            </div>
          )}
          {approved && (
            <div className="card">
              <h2>Latest reviewer-approved report</h2>
              <p>
                <button type="button" className="link"
                        onClick={() => approved.project && openRun(
                          approved.project,
                          approved.api_run_id, "/report")}>
                  {approved.project_name}
                </button>
                {" — "}
                {approved.decision ?? "approved"}
                {approved.finished_at || approved.started_at
                  ? ` · ${approved.finished_at ?? approved.started_at}`
                  : ""}
              </p>
              <p className="hint">Latest audit with an approve decision —
                not regulatory approval or ecological certification.</p>
            </div>
          )}
          {pendingReaudits.length > 0 && (
            <div className="card">
              <h2>Pending re-audits</h2>
              <p className="hint">Evidence changed since the latest
                completed audit — the manifest hash no longer matches.</p>
              <ul className="plain">
                {pendingReaudits.map((p) => (
                  <li key={p.project}>
                    <button type="button" className="link"
                            onClick={() => openRun(
                              p.project, p.api_run_id, "/reaudit")}>
                      {p.project_name}
                    </button>
                    <span className="hint">
                      {" "}— evidence manifest changed since the last audit
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <RecentAuditActivity runs={data.recent_runs}
                               onOpen={(r) => {
                                 if (r.project) {
                                   openRun(r.project, r.api_run_id,
                                           "/report");
                                 }
                               }} />
        </>
      )}
    </section>
  );
}
