import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, type DashboardData, type ReportsPage } from "../api/client";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import Button from "../components/ui/Button";
import { formatDateTime } from "../api/dashboardUtils";

const PAGE_SIZE = 25;

/** Global reports archive: every audit run across all projects, paginated
 *  via GET /reports, plus the latest reviewer-approved report from the
 *  dashboard feed. */
export default function GlobalReports() {
  const [data, setData] = useState<ReportsPage | null>(null);
  const [approved, setApproved] = useState<DashboardData["latest_approved_report"]>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);

  const load = useCallback(async (p: number) => {
    setLoading(true); setErr("");
    try {
      const [reports, dash] = await Promise.all([
        api.reports(p, PAGE_SIZE),
        api.dashboard(),
      ]);
      setData(reports);
      setApproved(dash.latest_approved_report);
      setPage(reports.page);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(1); }, [load]);

  const pbase = (p: string) => `/projects/${encodeURIComponent(p)}`;

  return (
    <div>
      <PageHeader title="Reports"
        subtitle="Audit reports across all projects — every audit run, newest first."
        actions={<Button variant="secondary" onClick={() => load(page)} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </Button>} />
      {err && <ErrorState message={err} onRetry={() => load(page)} />}
      {loading && !data && <LoadingState />}
      {data && (
        <>
          {approved && (
            <Card title="Latest reviewer-approved report">
              <p>
                <Link to={approved.project
                  ? `${pbase(approved.project)}/reports?run=${encodeURIComponent(approved.api_run_id)}`
                  : "/projects"}>
                  {approved.project_name}
                </Link>
                {" — "}
                <Badge tone="success">{approved.decision ?? "approved"}</Badge>
                {approved.finished_at || approved.started_at
                  ? ` · ${formatDateTime(approved.finished_at ?? approved.started_at)}`
                  : ""}
              </p>
              <p className="hint">Latest audit with an approve decision —
                not regulatory approval or ecological certification.</p>
            </Card>
          )}

          <Card title={`Report archive — ${data.total} run${data.total === 1 ? "" : "s"}`}
            padded={false}>
            {data.items.length === 0 && (
              <EmptyState title="No audit runs yet"
                message="Run an audit from a project's Audit section to generate a report." />
            )}
            {data.items.length > 0 && (
              <table>
                <thead>
                  <tr>
                    <th>Project</th><th>Run</th><th>Status</th>
                    <th>Findings</th><th>Decision</th><th>Started</th><th></th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((r) => (
                    <tr key={r.api_run_id}>
                      <td>{r.project
                        ? <Link to={pbase(r.project)}>{r.project_name || r.project}</Link>
                        : "—"}</td>
                      <td><code>{r.run_id || r.api_run_id}</code></td>
                      <td><Badge tone="neutral">{r.status}</Badge></td>
                      <td>{r.findings}</td>
                      <td>{r.decision ?? "—"}</td>
                      <td>{formatDateTime(r.started_at ?? r.created_at)}</td>
                      <td>
                        {r.project && (
                          <Link className="link"
                            to={`${pbase(r.project)}/reports?run=${encodeURIComponent(r.api_run_id)}`}>
                            Open report
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {data.total_pages > 1 && (
              <div className="pagination">
                <Button variant="secondary" size="sm"
                  disabled={page <= 1 || loading}
                  onClick={() => load(page - 1)}>
                  ← Previous
                </Button>
                <span className="hint">
                  Page {data.page} of {data.total_pages}
                </span>
                <Button variant="secondary" size="sm"
                  disabled={page >= data.total_pages || loading}
                  onClick={() => load(page + 1)}>
                  Next →
                </Button>
              </div>
            )}
          </Card>
          <p className="hint">
            The archive lists every audit run. For the full report of a
            specific audit, open it from the project's Reports tab.
          </p>
        </>
      )}
    </div>
  );
}
