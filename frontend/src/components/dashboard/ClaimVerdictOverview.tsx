import type { ClaimVerdictType } from "../../api/client";

const VERDICT_ORDER: ClaimVerdictType[] = [
  "supported", "partly_supported", "not_supported",
  "contradicted", "cannot_assess",
];

const VERDICT_LABELS: Record<ClaimVerdictType, string> = {
  supported: "Supported",
  partly_supported: "Partly supported",
  not_supported: "Not supported",
  contradicted: "Contradicted",
  cannot_assess: "Cannot assess",
};

/** Claim verdict distribution across the latest completed audit of each
 *  project. Claims without a stored verdict count as cannot_assess. */
export default function ClaimVerdictOverview({ counts, onSelect }: {
  counts: Partial<Record<ClaimVerdictType, number>>;
  onSelect?: (verdict: ClaimVerdictType) => void;
}) {
  const entries = VERDICT_ORDER.map((key) => ({
    key,
    label: VERDICT_LABELS[key],
    count: counts[key] ?? 0,
  }));
  const total = entries.reduce((n, e) => n + e.count, 0);
  const max = Math.max(0, ...entries.map((e) => e.count));
  return (
    <div className="card">
      <h2>Claim verdicts</h2>
      <p className="hint">Latest completed audit per project — every
        extracted claim counted once.</p>
      {total === 0 ? (
        <p className="hint">No claims assessed yet.</p>
      ) : (
        <div className="sev-bars">
          {entries.map((e) => (
            <button key={e.key} type="button"
                    className="sev-bar-row dashboard-click"
                    onClick={() => onSelect?.(e.key)}
                    aria-label={`Open ${e.label} claims: ${e.count}`}>
              <span className="sev-bar-label">{e.label}</span>
              <span className="sev-bar-track">
                <span className="sev-bar-fill sev-low"
                      style={{
                        width: `${max ? (e.count / max) * 100 : 0}%`,
                      }} />
              </span>
              <span className="sev-bar-count">{e.count}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
