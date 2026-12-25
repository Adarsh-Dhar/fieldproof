import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type RunRef, type RunStatus } from "../api/client";
import { useSelection } from "../api/selection";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import { formatDateTime } from "../api/dashboardUtils";

interface RunRow extends RunRef {
  detail?: RunStatus | null;
}

/** Audit → History: every run of the project with its status and links
 *  into findings, review and reports for that exact run. */
export default function AuditHistory() {
  const { projectId = "" } = useParams();
  const { project } = useSelection();
  const id = project || projectId;
  const [runs, setRuns] = useState<RunRow[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    setRuns(null); setErr("");
    if (!id) return;
    api.projectRuns(id).then(async (rs) => {
      // Enrich each run with its status detail where available.
      const rows = await Promise.all(rs.map(async (r) => {
        try {
          return { ...r, detail: await api.runStatus(r.api_run_id) };
        } catch {
          return { ...r, detail: null };
        }
      }));
      setRuns(rows);
    }).catch((e) => setErr(e?.message ?? String(e)));
  }, [id]);

  const base = `/projects/${encodeURIComponent(id)}`;

  return (
    <div>
      <PageHeader title="Audit history"
        subtitle="Every audit run recorded for this project." />
      {err && <ErrorState message={err} />}
      {!runs && !err && <LoadingState label="Loading runs…" />}
      {runs && runs.length === 0 && (
        <Card><EmptyState title="No audit runs yet"
          message="Start the first audit from the Audit summary page." /></Card>
      )}
      {runs && runs.length > 0 && (
        <Card padded={false}>
          <table>
            <thead>
              <tr>
                <th>Run</th><th>Status</th><th>Mode</th><th>Findings</th>
                <th>Decision</th><th>Created</th><th></th>
              </tr>
            </thead>
            <tbody>
              {runs.slice().reverse().map((r) => (
                <tr key={r.api_run_id}>
                  <td><code>{r.run_id || r.api_run_id}</code></td>
                  <td><Badge tone="neutral">{r.status}</Badge></td>
                  <td>{r.detail?.offline ? "offline" : "live"}</td>
                  <td>{r.detail?.findings ?? "—"}</td>
                  <td>{r.detail?.approval?.decision ?? "—"}</td>
                  <td>{formatDateTime(r.created_at)}</td>
                  <td className="row-links">
                    <Link className="link"
                      to={`${base}/audit/findings?run=${encodeURIComponent(r.api_run_id)}`}>
                      Findings</Link>
                    {" · "}
                    <Link className="link"
                      to={`${base}/review/queue?run=${encodeURIComponent(r.api_run_id)}`}>
                      Review</Link>
                    {" · "}
                    <Link className="link"
                      to={`${base}/reports?run=${encodeURIComponent(r.api_run_id)}`}>
                      Report</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
