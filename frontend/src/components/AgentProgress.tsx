import StatusBadge from "./StatusBadge";
import type { RunStatus } from "../api/client";

const STAGES = [
  "ingestion", "intake", "coverage_check", "timing_check",
  "methodology_check", "integrity_check", "claim_audit",
  "adversarial_review", "remediation", "approval",
];

/** Renders the REAL backend check_status map — no simulated progress. */
export default function AgentProgress({ status }: { status?: RunStatus }) {
  const map = status?.status ?? {};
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
    </div>
  );
}
