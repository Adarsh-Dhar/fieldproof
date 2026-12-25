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
import { isEmptyDashboard, metricCards } from "../api/dashboardUtils";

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

  // Dashboard totals span multiple projects: a click opens the most
  // relevant project/run rather than pretending one page holds the
  // cross-project total.
  function openRun(projectId: string, apiRunId: string, section: string,
                  qs = "") {
    setProject(projectId);
    // The ?run= param lets the project workspace restore this exact run —
    // setProject clears the selection, so URL state is the durable carrier.
    const params = new URLSearchParams(qs.replace(/^\?/, ""));
    params.set("run", apiRunId);
    navigate(`/projects/${encodeURIComponent(projectId)}/${section}` +
              `?${params.toString()}`);
  }

  function openProject(projectId: string) {
    navigate(`/projects/${encodeURIComponent(projectId)}`);
  }

  /** First recent run matching `pred`, or null. */
  function findRun(pred: (r: DashboardRun) => boolean) {
    return (data?.recent_runs ?? []).find(pred) ?? null;
  }

  /** Latest *completed* run of each project — the runs the aggregate
   *  metrics (findings, verdicts, severity, remediation) actually
   *  describe. A failed/running/awaiting run must not be opened for them. */
  function completedRuns(): DashboardRun[] {
    return (data?.projects ?? [])
      .map((p) => p.latest_completed_run)
      .filter((r): r is DashboardRun => !!r);
  }

  function metricClick(key: string) {
    if (!data) return;
    switch (key) {
      case "projects":
      case "total_audits":
      case "completed_audits":
        navigate("/projects");
        return;
      case "awaiting_approval": {
        const r = findRun((x) => x.status === "awaiting_approval");
        if (r?.project) openRun(r.project, r.api_run_id, "review/approval");
        else navigate("/work");
        return;
      }
      case "latest_findings": {
        const r = completedRuns().find((x) => (x.findings ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "audit/findings");
        else navigate("/projects");
        return;
      }
      case "pending_reviews": {
        const r = completedRuns().find((x) => (x.pending_reviews ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "review/queue");
        else navigate("/work");
        return;
      }
      case "open_evidence_requests": {
        const r = completedRuns()
          .find((x) => (x.open_evidence_requests ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "review/queue");
        else navigate("/work");
        return;
      }
      case "pending_reaudits": {
        const p = data.pending_reaudit_projects?.[0];
        if (p) openRun(p.project, p.api_run_id, "review/reaudit");
        else navigate("/work");
        return;
      }
      default:
        navigate("/projects");
    }
  }

  function openSeverity(severity: string) {
    // Open the run whose completed audit actually produced the count.
    const r = completedRuns().find((x) =>
      (x.severity_counts?.[severity] ?? 0) > 0);
    const qs = `?severity=${encodeURIComponent(severity)}`;
    if (r?.project) {
      openRun(r.project, r.api_run_id, "audit/findings", qs);
    } else {
      navigate(`/projects${qs}`);
    }
  }

  function openVerdict(verdict: ClaimVerdictType) {
    const r = completedRuns().find((x) =>
      (x.verdict_counts?.[verdict] ?? 0) > 0);
    const qs = `?verdict=${encodeURIComponent(verdict)}`;
    if (r?.project) {
      openRun(r.project, r.api_run_id, "audit/claims", qs);
    } else {
      navigate(`/projects${qs}`);
    }
  }

  function openRemediation(status?: string) {
    const r = completedRuns().find((x) =>
      (x.action_counts?.total ?? 0) > 0);
    const qs = status
      ? `?tracking=${encodeURIComponent(status)}` : "";
    const section = status ? "audit/findings" : "review/comparison";
    if (r?.project) {
      openRun(r.project, r.api_run_id, section, qs);
    } else {
      navigate(status ? `/projects${qs}` : "/projects");
    }
  }

  const remediation = data?.summary.remediation_counts;
  const approved = data?.latest_approved_report ?? null;
  const remediationRows: [string, number][] = remediation ? [
    ["proposed", remediation.proposed],
    ["in_progress", remediation.in_progress],
    ["awaiting_reaudit", remediation.awaiting_reaudit],
  ] : [];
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
            <div className="card">
              <h2>Remediation tracking</h2>
              <p className="hint">Human-recorded progress on suggested
                actions — not verified outcomes. Re-audit comparisons
                determine whether findings actually resolved.</p>
              <p>
                {remediation.total} action(s):{" "}
                {remediationRows.map(([status, count]) => (
                  <span key={status}>
                    {" "}
                    <button type="button" className="link"
                            onClick={() => openRemediation(status)}
                            aria-label={`Open ${count} ${status.replace(/_/g, " ")} remediation records`}>
                      {count} {status.replace(/_/g, " ")}
                    </button>
                  </span>
                ))}
                {" · "}
                <button type="button" className="link"
                        onClick={() => openRemediation()}
                        aria-label="Open remediation comparison">
                  comparison
                </button>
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
                          approved.api_run_id, "reports")}>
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
                              p.project, p.api_run_id, "review/reaudit")}>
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
                                           "reports");
                                 }
                               }}
                               onOpenFindings={(r) => {
                                 if (r.project) {
                                   openRun(r.project, r.api_run_id,
                                           "audit/findings");
                                 }
                               }} />
        </>
      )}
    </section>
  );
}
