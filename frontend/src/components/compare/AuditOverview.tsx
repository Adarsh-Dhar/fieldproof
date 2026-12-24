import type { ComparisonBaseline } from "../../api/client";
import { shortHash } from "../../api/compareUtils";
import StatusBadge from "../StatusBadge";

function RunColumn({ title, r }: { title: string; r: any }) {
  if (!r) return null;
  return (
    <div className="compare-run">
      <h3>{title}</h3>
      <dl className="meta">
        <dt>Run</dt><dd><code>{r.api_run_id ?? r.run_id}</code></dd>
        <dt>Internal ID</dt><dd><code>{r.run_id}</code></dd>
        <dt>Decision</dt>
        <dd><StatusBadge value={r.decision || "pending"} /></dd>
        <dt>Decided at</dt>
        <dd>{r.decided_at ? new Date(r.decided_at).toLocaleString() : "—"}</dd>
        <dt>Mode</dt><dd>{r.mode ?? "—"}</dd>
        <dt>Manifest SHA-256</dt>
        <dd className="sha"><code>{shortHash(r.manifest_sha256)}</code></dd>
      </dl>
    </div>
  );
}

/** Section A — before/after audit header with baseline metadata. */
export default function AuditOverview({ baseline, project }:
  { baseline?: ComparisonBaseline; project: string }) {
  if (!baseline) return null;
  return (
    <div className="card compare-overview">
      <div className="compare-overview-head">
        <strong>{project}</strong>
        <span className="hint">
          Baseline: latest approved audit of this project ·
          rejected and other-project runs are never used
        </span>
      </div>
      <div className="compare-runs">
        <RunColumn title="Previous audit (baseline)"
                   r={baseline.previous} />
        <div className="compare-arrow" aria-hidden>→</div>
        <RunColumn title="Current audit" r={baseline.current} />
      </div>
    </div>
  );
}
