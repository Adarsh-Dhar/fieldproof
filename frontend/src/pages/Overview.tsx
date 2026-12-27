import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight, FileCheck2, Network, Play, ScanSearch,
} from "lucide-react";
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
import Card from "../components/ui/Card";
import Button from "../components/ui/Button";
import { isEmptyDashboard, metricCards } from "../api/dashboardUtils";
import MethodologyStatus from "../components/MethodologyStatus";
import { useAuth } from "../context/AuthContext";

/** Dashboard metric keys → My Work filter keys. The names differ, so a
 *  raw `?filter=` hand-off would land on "all" instead of the bucket the
 *  user clicked. */
const WORK_FILTER_MAP: Record<string, string> = {
  awaiting_approval: "approvals",
  pending_reviews: "reviews",
  open_evidence_requests: "evidence",
  pending_reaudits: "reaudits",
};

const workFilter = (key: string) => WORK_FILTER_MAP[key] ?? key;

export default function Overview() {
  const navigate = useNavigate();
  const { setProject } = useSelection();
  const { can } = useAuth();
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
        else navigate(`/work?filter=${workFilter(key)}`);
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
        else navigate(`/work?filter=${workFilter(key)}`);
        return;
      }
      case "open_evidence_requests": {
        const r = completedRuns()
          .find((x) => (x.open_evidence_requests ?? 0) > 0);
        if (r?.project) openRun(r.project, r.api_run_id, "review/queue");
        else navigate(`/work?filter=${workFilter(key)}`);
        return;
      }
      case "pending_reaudits": {
        const p = data.pending_reaudit_projects?.[0];
        if (p) openRun(p.project, p.api_run_id, "review/reaudit");
        else navigate(`/work?filter=${workFilter(key)}`);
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
  const completedAuditTo = approved?.project
    ? `/projects/${encodeURIComponent(approved.project)}` +
      `/reports?run=${encodeURIComponent(approved.api_run_id)}`
    : "/reports";
  const remediationRows: [string, number][] = remediation ? [
    ["proposed", remediation.proposed],
    ["in_progress", remediation.in_progress],
    ["awaiting_reaudit", remediation.awaiting_reaudit],
  ] : [];
  const pendingReaudits = data?.pending_reaudit_projects ?? [];

  return (
    <section>
      {/* Command centre — the first thing a judge sees. Four clear
          actions carry the whole product story; analytics stay below. */}
      <div className="overview-hero">
        <div className="overview-hero-copy">
          <div className="overview-eyebrow">
            AI-Powered Ecological Evidence Auditing
          </div>
          <h2>Every ecological conclusion, traceable to its evidence.</h2>
          <p>
            Eight specialist agents run deterministic ecological checks and
            adversarial claim review — with human oversight on every
            decision and fully traceable evidence.
          </p>
        </div>
        <div className="overview-actions" aria-label="Getting started">
          <Link to="/demo" className="overview-action primary">
            <span className="overview-action-icon"><Play size={18} /></span>
            <span className="overview-action-text">
              <strong>Start guided demonstration</strong>
              <small>Recommended seven-minute judge walkthrough</small>
            </span>
            <ArrowRight size={16} className="overview-action-arrow" />
          </Link>
          <Link to="/projects" className="overview-action">
            <span className="overview-action-icon"><ScanSearch size={18} /></span>
            <span className="overview-action-text">
              <strong>Explore demonstration projects</strong>
              <small>Clean, flawed and corrected synthetic submissions</small>
            </span>
            <ArrowRight size={16} className="overview-action-arrow" />
          </Link>
          <Link to="/architecture" className="overview-action">
            <span className="overview-action-icon"><Network size={18} /></span>
            <span className="overview-action-text">
              <strong>Explore agent architecture</strong>
              <small>Eight agents, tools, deliberation, execution, reliability</small>
            </span>
            <ArrowRight size={16} className="overview-action-arrow" />
          </Link>
          <Link to={completedAuditTo} className="overview-action">
            <span className="overview-action-icon"><FileCheck2 size={18} /></span>
            <span className="overview-action-text">
              <strong>View completed audit</strong>
              <small>
                {approved
                  ? `Recorded example — ${approved.project_name}`
                  : "Recorded example with all its evidence"}
              </small>
            </span>
            <ArrowRight size={16} className="overview-action-arrow" />
          </Link>
        </div>
      </div>

      <div className="overview-head">
        <div>
          <h1>Overview</h1>
          <p className="page-subtitle">
            Welcome — your ecological audit workspace. Outstanding work is
            shown first; analytics follow below.
          </p>
        </div>
        <div className="row">
          <Link to="/presentation" className="btn btn-secondary btn-md">Presenter mode</Link>
          {can("projects.manage") &&
            <Link to="/new"><Button>New project</Button></Link>}
          <button onClick={load} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      <MethodologyStatus />
      {loading && !data && <p className="hint">Loading dashboard…</p>}
      {data && isEmptyDashboard(data) && !error && (
        <Card>
          <p>No projects yet. Create a project or try the{" "}
            <a className="link" href="#/demo">guided demo</a> to see
            FieldProof in action.</p>
        </Card>
      )}
      {data && !isEmptyDashboard(data) && (
        <>
          {/* 2. Outstanding work first — pending actions outrank analytics. */}
          <div className="overview-grid">
            <Card title="My work"
              actions={<Link className="link" to="/work">Open My Work →</Link>}>
              <div className="metric-grid" style={{ marginBottom: 0 }}>
                {metricCards(data)
                  .filter((m) => ["awaiting_approval", "pending_reviews",
                                   "open_evidence_requests",
                                   "pending_reaudits"].includes(m.key))
                  .map((m) => (
                    <MetricCard key={m.key} label={m.label} value={m.value}
                      onClick={() =>
                        navigate(`/work?filter=${workFilter(m.key)}`)} />
                  ))}
              </div>
              {pendingReaudits.length > 0 && (
                <ul className="plain" style={{ marginTop: 10 }}>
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
              )}
            </Card>
          </div>

          {/* 3. Active projects */}
          <h2>Active projects</h2>
          <div className="project-grid">
            {data.projects.map((p) => (
              <ProjectCard key={p.id} project={p} onOpen={openProject} />
            ))}
          </div>

          {/* 4. Latest approved report */}
          {approved && (
            <Card title="Latest reviewer-approved report">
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
            </Card>
          )}

          {/* 5. Recent activity */}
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

          {/* 6. Audit analytics + severity distribution */}
          <h2>Audit analytics</h2>
          <div className="metric-grid">
            {metricCards(data).map((m) => (
              <MetricCard key={m.key} label={m.label} value={m.value}
                          onClick={() => metricClick(m.key)} />
            ))}
          </div>
          <SeverityOverview counts={data.summary.severity_counts}
                            onSelect={openSeverity} />

          {/* 7. Claim verdicts */}
          <ClaimVerdictOverview
            counts={data.summary.claim_verdict_counts}
            onSelect={openVerdict} />

          {/* 8. Remediation analytics */}
          {remediation && remediation.total > 0 && (
            <Card title="Remediation tracking">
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
            </Card>
          )}
        </>
      )}
    </section>
  );
}
