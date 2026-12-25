import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, type DashboardData, type DashboardRun }
  from "../api/client";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import { formatDateTime } from "../api/dashboardUtils";

/** Cross-project work queue built from the dashboard aggregate. These are
 *  project-level pending counts — not individually assigned tasks — so the
 *  page links into each project's review surfaces rather than pretending
 *  per-user ownership the backend does not yet model. */
export default function MyWork() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      setData(await api.dashboard());
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const s = data?.summary;
  const pbase = (p: string) => `/projects/${encodeURIComponent(p)}`;

  /** First completed run of a project matching `pred`, with its project id. */
  function findProjectRun(pred: (r: DashboardRun) => boolean) {
    for (const p of data?.projects ?? []) {
      const r = p.latest_completed_run;
      if (r && r.project && pred(r)) return { project: r.project, run: r };
    }
    return null;
  }

  const groups = data && s ? [
    {
      label: "Pending reviews", count: s.pending_reviews,
      hint: "Findings awaiting an ecologist decision",
      target: (() => {
        const f = findProjectRun((r) => (r.pending_reviews ?? 0) > 0);
        return f ? `${pbase(f.project)}/review/queue?run=${encodeURIComponent(f.run.api_run_id)}` : "/projects";
      })(),
    },
    {
      label: "Approvals", count: s.awaiting_approval,
      hint: "Audits paused at the human approval step",
      target: (() => {
        const r = data.recent_runs.find((x) =>
          x.status === "awaiting_approval" && x.project);
        return r ? `${pbase(r.project!)}/review/approval?run=${encodeURIComponent(r.api_run_id)}` : "/projects";
      })(),
    },
    {
      label: "Evidence requests", count: s.open_evidence_requests,
      hint: "Open requests for additional evidence",
      target: (() => {
        const f = findProjectRun((r) => (r.open_evidence_requests ?? 0) > 0);
        return f ? `${pbase(f.project)}/review/queue?run=${encodeURIComponent(f.run.api_run_id)}` : "/projects";
      })(),
    },
    {
      label: "Re-audits", count: s.pending_reaudits ?? 0,
      hint: "Evidence changed since the last audit",
      target: data.pending_reaudit_projects[0]
        ? `${pbase(data.pending_reaudit_projects[0].project)}/review/reaudit?run=${encodeURIComponent(data.pending_reaudit_projects[0].api_run_id)}`
        : "/projects",
    },
  ] : [];

  return (
    <div>
      <PageHeader title="My Work"
        subtitle="Pending actions across all projects."
        actions={<button onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>} />
      {err && <ErrorState message={err} onRetry={load} />}
      {loading && !data && <LoadingState />}
      {data && (
        <>
          <div className="metric-grid">
            {groups.map((g) => (
              <Link key={g.label} to={g.target}
                    className="metric-card dashboard-click ui-metric-link"
                    style={{ textDecoration: "none", color: "inherit" }}
                    title={g.hint}>
                <div className="metric-value">{g.count}</div>
                <div className="metric-label">{g.label}</div>
              </Link>
            ))}
          </div>
          <p className="hint">
            Counts are aggregated per project — open a project to action them.
          </p>

          {data.pending_reaudit_projects.length > 0 && (
            <Card title="Re-audits required">
              <ul className="plain">
                {data.pending_reaudit_projects.map((p) => (
                  <li key={p.project}>
                    <Link to={`${pbase(p.project)}/review/reaudit`}>
                      {p.project_name}
                    </Link>
                    <span className="hint"> — evidence manifest changed
                      since the last audit</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Awaiting approval">
            {data.recent_runs.filter((r) => r.status === "awaiting_approval")
              .length === 0 && <EmptyState title="Nothing awaiting approval" />}
            <ul className="plain">
              {data.recent_runs
                .filter((r) => r.status === "awaiting_approval")
                .map((r) => (
                  <li key={r.api_run_id}>
                    {r.project && (
                      <Link to={`${pbase(r.project)}/review/approval?run=${encodeURIComponent(r.api_run_id)}`}>
                        {r.project}
                      </Link>
                    )}
                    <span className="hint">
                      {" "}— run <code>{r.run_id || r.api_run_id}</code>
                      {r.started_at ? ` · ${formatDateTime(r.started_at)}` : ""}
                    </span>
                  </li>
                ))}
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}
