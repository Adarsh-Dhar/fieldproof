import StatusBadge from "./StatusBadge";
import type { RunStatus } from "../api/client";

const STAGES = [
  "ingestion", "intake", "coverage_check", "timing_check",
  "methodology_check", "integrity_check", "claim_audit",
  "adversarial_review", "remediation", "approval",
];

/** True when the error text indicates provider quota exhaustion rather
 *  than a transient failure — worth distinguishing for the operator. */
function isQuotaError(msg: string): boolean {
  const low = msg.toLowerCase();
  return low.includes("quota") || low.includes("resource_exhausted") ||
         low.includes("rate limit") || low.includes("429");
}

/** Renders the REAL backend check_status map — no simulated progress —
 *  plus any persisted per-agent failure records. */
export default function AgentProgress({ status }: { status?: RunStatus }) {
  const map = status?.status ?? {};
  const errors = status?.agent_errors ?? {};
  const failed = Object.values(errors).filter((e) => e?.error);
  return (
    <div className="progress">
      {STAGES.map((s) => (
        <div key={s} className="progress-row">
          <span className="progress-name">{s.replace(/_/g, " ")}</span>
          <StatusBadge value={map[s]} />
        </div>
      ))}
      {Object.keys(map)
        .filter((k) => !STAGES.includes(k as any))
        .map((k) => (
          <div key={k} className="progress-row">
            <span className="progress-name">{k.replace(/_/g, " ")}</span>
            <StatusBadge value={map[k]} />
          </div>
        ))}
      {failed.length > 0 && (
        <div className="agent-errors">
          <p className="error">
            <strong>{failed.length} agent stage
            {failed.length === 1 ? "" : "s"} failed.</strong>{" "}
            These stages did not complete — the assessment below is
            incomplete and must not be treated as a clean audit.
          </p>
          {failed.map((e, i) => (
            <p key={i} className="error" style={{ margin: "4px 0" }}>
              <strong>{e.agent ?? "agent"}:</strong>{" "}
              {isQuotaError(e.error ?? "")
                ? "provider quota/rate limit exhausted — "
                : ""}
              {e.error}
              {e.attempts ? ` (after ${e.attempts} attempts)` : ""}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
