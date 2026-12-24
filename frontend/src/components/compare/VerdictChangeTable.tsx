import type { VerdictChange } from "../../api/client";
import {
  formatVerdictChange, reviewerStatus,
} from "../../api/compareUtils";
import StatusBadge from "../StatusBadge";

/** Section E — claim verdict transitions between audits. */
export default function VerdictChangeTable({ changes }:
  { changes: VerdictChange[] }) {
  if (!changes?.length) {
    return (
      <div className="card">
        <h2>Claim verdict changes</h2>
        <p className="hint">No claim verdicts changed between the two
          audits.</p>
      </div>
    );
  }
  return (
    <div className="card">
      <h2>Claim verdict changes <span className="hint">({changes.length})</span></h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th>Claim</th><th>Verdict</th><th>Evidence cited</th>
              <th>Reviewer status</th></tr>
          </thead>
          <tbody>
            {changes.map((v) => (
              <tr key={v.claim}>
                <td><code>{v.claim}</code></td>
                <td>
                  <StatusBadge value={v.was} />{" → "}
                  <StatusBadge value={v.now} />
                  <div className="hint">{formatVerdictChange(v)}</div>
                </td>
                <td>
                  {!!v.evidence?.length
                    ? v.evidence.map((e) => <code key={e}>{e} </code>)
                    : <span className="hint">—</span>}
                </td>
                <td><StatusBadge value={reviewerStatus(v)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
