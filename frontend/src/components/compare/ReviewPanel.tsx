import { Link } from "react-router-dom";
import type { FindingDiff, RunComparison } from "../../api/client";
import { findingHref, outcomeLabel } from "../../api/compareUtils";
import StatusBadge from "../StatusBadge";

/** Section G — items that need a human: disputed claims and findings whose
 *  outcome could not be verified automatically. */
export default function ReviewPanel({ cmp }:
  { cmp: RunComparison }) {
  const needsReview = (cmp.finding_diffs ?? []).filter(
    (d) => d.outcome === "requires_review" || d.outcome === "unverified");
  const disputed = cmp.disputed ?? [];
  const verdictByClaim = new Map(
    (cmp.verdict_changes ?? []).map((v) => [v.claim, v]));
  if (!needsReview.length && !disputed.length) return null;
  return (
    <div className="card compare-review">
      <h2>Human review required</h2>
      <p className="hint">
        These items cannot be resolved automatically — a reviewer must
        confirm them before the re-audit can be approved.
      </p>
      {!!disputed.length && (
        <>
          <h3>Disputed / challenged claims</h3>
          <ul className="plain">
            {disputed.map((cid) => {
              const v = verdictByClaim.get(cid);
              return (
                <li key={cid}>
                  <code>{cid}</code>{" "}
                  {v && <StatusBadge value={v.disputed ? "disputed"
                    : "review_required"} />}{" "}
                  <span className="hint">
                    {v ? `${v.was} → ${v.now}` : ""}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {!!needsReview.length && (
        <>
          <h3>Findings needing review</h3>
          <ul className="plain">
            {needsReview.map((d: FindingDiff) => (
              <li key={d.finding_id}>
                <Link to={findingHref(d)}><code>{d.finding_id}</code></Link>{" "}
                <StatusBadge value={d.severity} />{" "}
                <span className="hint">{outcomeLabel(d.outcome)} — {d.reason}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
