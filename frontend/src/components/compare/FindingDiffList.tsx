import { Link } from "react-router-dom";
import type { FindingDiff } from "../../api/client";
import {
  findingHref, outcomeBadgeValue, outcomeLabel,
} from "../../api/compareUtils";
import { resolveEligible, workbenchHref } from "../../api/reviewUtils";
import StatusBadge from "../StatusBadge";

function DiffCard({ d, workbenchRun }: { d: FindingDiff;
                                      workbenchRun?: string }) {
  return (
    <div className={`finding compare-diff diff-${d.outcome}`}>
      <div className="finding-head">
        <Link to={findingHref(d)}>
          <code>{d.finding_id}</code>
        </Link>{" "}
        <StatusBadge value={d.severity} />{" "}
        <StatusBadge value={outcomeBadgeValue(d.outcome)} />{" "}
        <span className="hint">{outcomeLabel(d.outcome)}</span>{" "}
        <span className="rule">{d.rule}</span>{" "}
        <span className="node">{d.node} · {d.subject}</span>
      </div>
      <p>{d.message}</p>
      <p className="hint compare-reason">{d.reason}</p>
      {!!d.evidence?.length && (
        <div className="evidence">
          <span className="ev-label">evidence: </span>
          {d.evidence.map((e) => <code key={e}>{e}</code>)}
        </div>
      )}
      {!!d.changed_evidence_files?.length && (
        <p className="error">
          changed evidence: {d.changed_evidence_files.join(", ")}
        </p>
      )}
      <div className="hint compare-meta">
        {d.action_type
          ? <>action: <code>{d.action_type}</code>
              {d.action_status ? ` (${d.action_status})` : ""} · </>
          : null}
        {d.closing_test
          ? <>closing test: <em>{d.closing_test}</em></>
          : "no closing test recorded"}
        {d.closing_test_check && (
          <> · check <code>{d.closing_test_check}</code>
            {d.closing_test_status ? ` (${d.closing_test_status})` : ""}</>)}
        {d.closing_test_result && (
          <> · result <StatusBadge value={d.closing_test_result} /></>)}
        {d.closing_test_basis === "human_disposition" && (
          <> · resolved by human disposition</>)}
      </div>
      <p className="hint">
        opens in run{" "}
        <code>{d.outcome === "new" || d.outcome === "still_open"
          ? d.current_run : d.previous_run}</code>
        {workbenchRun && resolveEligible(d) && (
          <>{" · "}
            <Link to={workbenchHref(workbenchRun,
                                    { finding: d.finding_id })}>
              Review disposition</Link></>)}
      </p>
    </div>
  );
}

const SEV_RANK: Record<string, number> = {
  critical: 0, high: 1, medium: 2, low: 3,
};

/** Section C — structured per-finding differences. */
export default function FindingDiffList({ diffs, workbenchRun }:
  { diffs: FindingDiff[]; workbenchRun?: string }) {
  if (!diffs?.length) {
    return (
      <div className="card">
        <h2>Finding differences</h2>
        <p className="hint">No findings were recorded in either audit.</p>
      </div>
    );
  }
  const order = ["requires_review", "unverified", "not_applicable", "new",
    "still_open", "resolved"];
  const sorted = [...diffs].sort((a, b) =>
    (order.indexOf(a.outcome) - order.indexOf(b.outcome)) ||
    ((SEV_RANK[a.severity] ?? 9) - (SEV_RANK[b.severity] ?? 9)) ||
    a.finding_id.localeCompare(b.finding_id));
  return (
    <div className="card">
      <h2>Finding differences <span className="hint">({diffs.length})</span></h2>
      <p className="hint">
        Each card explains why a finding resolved, remains open, is new, or
        needs review. Links open the exact finding in the audit run it
        belongs to.
      </p>
      {sorted.map((d) => <DiffCard key={d.finding_id} d={d}
                                   workbenchRun={workbenchRun} />)}
    </div>
  );
}
