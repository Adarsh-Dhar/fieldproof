import type { ComparisonSummary } from "../../api/compareUtils";

const ITEMS: { key: keyof ComparisonSummary; label: string; cls?: string }[] = [
  { key: "resolved", label: "resolved", cls: "ok" },
  { key: "still_open", label: "still open" },
  { key: "new", label: "new", cls: "error" },
  { key: "requires_review", label: "requires review", cls: "error" },
  { key: "unverified", label: "unverified" },
  { key: "not_applicable", label: "not applicable" },
  { key: "disputed", label: "disputed", cls: "error" },
  { key: "changed_files", label: "files changed" },
];

/** Section B — outcome counters. */
export default function SummaryCounters({ summary }:
  { summary: ComparisonSummary }) {
  return (
    <div className="card compare-summary">
      <div className="map-counts">
        {ITEMS.map((it) => (
          <span key={it.key} className={it.cls}>
            <strong>{summary[it.key]}</strong> {it.label}
          </span>
        ))}
      </div>
    </div>
  );
}
