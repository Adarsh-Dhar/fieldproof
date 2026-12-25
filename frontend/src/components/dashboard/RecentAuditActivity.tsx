import StatusBadge from "../StatusBadge";
import type { DashboardRun } from "../../api/client";
import { formatDateTime, sortRecentRuns }
  from "../../api/dashboardUtils";

/** Recent audit activity across all projects, newest first. Rows are
 *  keyboard-accessible buttons that open the run's report; the findings
 *  count drills into that run's findings list. */
export default function RecentAuditActivity({ runs, onOpen,
                                               onOpenFindings }: {
  runs: DashboardRun[];
  onOpen?: (run: DashboardRun) => void;
  onOpenFindings?: (run: DashboardRun) => void;
}) {
  const sorted = sortRecentRuns(runs);
  const openFindings = onOpenFindings ?? onOpen;
  return (
    <div className="card">
      <h2>Recent audit activity</h2>
      {sorted.length === 0 ? (
        <p className="hint">No audit runs recorded yet.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Project</th><th>Status</th><th>Mode</th>
              <th>Decision</th><th>Started</th><th>Findings</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={`${r.project ?? ""}:${r.api_run_id}`}>
                <td>
                  <button type="button" className="link"
                          onClick={() => onOpen?.(r)}
                          aria-label={`Open report for ${r.project ?? "run"}`}>
                    {r.project ?? "—"}
                  </button>
                </td>
                <td><StatusBadge value={r.status} /></td>
                <td>{r.mode}</td>
                <td>{r.decision
                  ? <StatusBadge value={r.decision} /> : "—"}</td>
                <td>{formatDateTime(r.started_at ?? r.created_at)}</td>
                <td>
                  <button type="button" className="link"
                          onClick={() => openFindings?.(r)}
                          aria-label={`Open ${r.findings} findings for ${r.project ?? "run"}`}>
                    {r.findings}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
