import { Link } from "react-router-dom";
import type { ActionOutcome, FindingDiff } from "../../api/client";
import { findingHref } from "../../api/compareUtils";
import StatusBadge from "../StatusBadge";

const RESULT_BADGE: Record<string, string> = {
  resolved: "passed", still_open: "failed", new: "new",
  requires_review: "review_required", unverified: "unknown",
};

/** Section F — remediation/action outcomes per finding. */
export default function RemediationTable({ outcomes, diffs }:
  { outcomes: ActionOutcome[]; diffs?: FindingDiff[] }) {
  if (!outcomes?.length) {
    return (
      <div className="card">
        <h2>Remediation outcomes</h2>
        <p className="hint">No remediation actions were recorded for the
          baseline findings.</p>
      </div>
    );
  }
  const byId = new Map((diffs ?? []).map((d) => [d.finding_id, d]));
  return (
    <div className="card">
      <h2>Remediation outcomes <span className="hint">({outcomes.length})</span></h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th>Finding</th><th>Action</th><th>Status</th>
              <th>Closing test</th><th>Result</th><th>Review reason</th></tr>
          </thead>
          <tbody>
            {outcomes.map((o) => {
              const d = byId.get(o.finding_id);
              const href = d ? findingHref(d) : "/findings";
              return (
                <tr key={o.finding_id}>
                  <td><Link to={href}><code>{o.finding_id}</code></Link>
                    <div className="hint">{o.message}</div></td>
                  <td>{o.action_type || "—"}</td>
                  <td>{o.action_status
                    ? <StatusBadge value={o.action_status} /> : "—"}</td>
                  <td className="hint">{o.closing_test || "—"}
                    {o.closing_test_result && (
                      <> · <StatusBadge value={o.closing_test_result} /></>)}
                  </td>
                  <td><StatusBadge value={RESULT_BADGE[o.result] ?? o.result} /></td>
                  <td className="hint">
                    {o.result === "requires_review" || o.result === "unverified"
                      ? (d?.reason ?? "requires human review")
                      : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
