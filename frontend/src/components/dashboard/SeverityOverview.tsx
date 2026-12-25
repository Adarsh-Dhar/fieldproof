import { severityEntries, severityBarPercents }
  from "../../api/dashboardUtils";

/** Latest-run finding severity distribution across all projects, rendered
 *  as lightweight CSS bars (no chart library). Each row is clickable and
 *  reports the selected severity via onSelect. */
export default function SeverityOverview({ counts, onSelect }: {
  counts: Record<string, number>;
  onSelect?: (severity: string) => void;
}) {
  const entries = severityEntries(counts);
  const pcts = severityBarPercents(counts);
  const total = entries.reduce((n, e) => n + e.count, 0);
  return (
    <div className="card">
      <h2>Findings by severity</h2>
      <p className="hint">Latest completed audit per project — not a
        compliance score.</p>
      {total === 0 ? (
        <p className="hint">No findings in the latest audits.</p>
      ) : (
        <div className="sev-bars">
          {entries.map((e) => (
            <button key={e.key} type="button"
                    className="sev-bar-row dashboard-click"
                    onClick={() => onSelect?.(e.key)}
                    aria-label={`Open ${e.label} findings: ${e.count}`}>
              <span className="sev-bar-label">{e.label}</span>
              <span className="sev-bar-track">
                <span className={`sev-bar-fill sev-${e.key}`}
                      style={{ width: `${pcts[e.key] ?? 0}%` }} />
              </span>
              <span className="sev-bar-count">{e.count}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
