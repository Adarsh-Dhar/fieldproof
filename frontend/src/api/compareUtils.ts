// Pure helpers for the Run Comparison Explorer — kept UI-free so they can
// be unit-tested without rendering.
import type {
  ChangedFileDetail, CompareData, FindingDiff, FindingOutcome,
  RunComparison, VerdictChange,
} from "./client";

export const OUTCOME_ORDER: FindingOutcome[] = [
  "resolved", "still_open", "new", "requires_review", "unverified",
  "not_applicable",
];

export const OUTCOME_LABELS: Record<string, string> = {
  resolved: "Resolved",
  still_open: "Still open",
  new: "New",
  requires_review: "Requires review",
  unverified: "Unverified",
  not_applicable: "Not applicable",
};

/** Badge value understood by StatusBadge for a finding outcome. */
export function outcomeBadgeValue(outcome: string): string {
  switch (outcome) {
    case "resolved": return "passed";
    case "still_open": return "failed";
    case "new": return "new";
    case "requires_review": return "review_required";
    case "unverified": return "unknown";
    case "not_applicable": return "not_applicable";
    default: return "unknown";
  }
}

export function outcomeLabel(outcome: string): string {
  return OUTCOME_LABELS[outcome] ?? outcome.replace(/_/g, " ");
}

export interface ComparisonSummary {
  resolved: number;
  still_open: number;
  new: number;
  requires_review: number;
  unverified: number;
  not_applicable: number;
  disputed: number;
  changed_files: number;
}

/** Outcome counters derived from the structured finding diffs when present,
 *  falling back to the legacy string arrays. */
export function summarize(cmp: RunComparison | null | undefined): ComparisonSummary {
  const empty: ComparisonSummary = {
    resolved: 0, still_open: 0, new: 0, requires_review: 0,
    unverified: 0, not_applicable: 0, disputed: 0, changed_files: 0,
  };
  if (!cmp) return empty;
  const s = { ...empty };
  if (cmp.finding_diffs?.length) {
    for (const d of cmp.finding_diffs) {
      const key = d.outcome as keyof Omit<ComparisonSummary,
        "disputed" | "changed_files">;
      if (key in s) (s as any)[key] += 1;
    }
  } else {
    s.resolved = cmp.resolved?.length ?? 0;
    s.still_open = cmp.still_open?.length ?? 0;
    s.new = cmp.new?.length ?? 0;
    s.requires_review = cmp.requires_review?.length ?? 0;
    s.unverified = cmp.unverified?.length ?? 0;
    s.not_applicable = (cmp as any).not_applicable?.length ?? 0;
  }
  s.disputed = cmp.disputed?.length ?? 0;
  s.changed_files = cmp.changed_files?.length ?? 0;
  return s;
}

export function isEmptyComparison(cmp: RunComparison | null | undefined): boolean {
  if (!cmp) return true;
  const s = summarize(cmp);
  return !cmp.finding_diffs?.length
    && !cmp.verdict_changes?.length
    && !cmp.changed_files?.length
    && !cmp.disputed?.length
    && s.resolved + s.still_open + s.new
       + s.requires_review + s.unverified + s.not_applicable === 0;
}

/** Classify a changed-file entry. Prefers the backend's change_type; falls
 *  back to inferring from which SHA-256 side is present. */
export function fileChangeType(d: ChangedFileDetail): string {
  if (d.change_type === "added" || d.change_type === "removed"
      || d.change_type === "modified") return d.change_type;
  if (!d.previous_sha256 && d.current_sha256) return "added";
  if (d.previous_sha256 && !d.current_sha256) return "removed";
  return "modified";
}

/** Findings to show for a legacy string-array section, mapped back to diffs
 *  when structured data exists (keeps old payloads working). */
export function diffsByOutcome(cmp: RunComparison | null | undefined,
                                outcome: string): FindingDiff[] {
  return (cmp?.finding_diffs ?? []).filter((d) => d.outcome === outcome);
}

/** Route to the exact finding in the audit run it belongs to. Resolved /
 *  requires-review / unverified outcomes point at the baseline (previous)
 *  run; new and still-open outcomes point at the current run. The backend
 *  already resolves API-addressable run ids into `link_run`. */
export function findingHref(diff: FindingDiff): string {
  const run = diff.link_run
    ?? diff.current_run ?? diff.previous_run ?? "";
  const finding = diff.link_finding ?? diff.finding_id;
  const params = new URLSearchParams();
  if (run) params.set("run", run);
  if (finding) params.set("finding", finding);
  const q = params.toString();
  return `/findings${q ? `?${q}` : ""}`;
}

export function shortHash(hash?: string | null): string {
  if (!hash) return "—";
  return hash.length > 16 ? `${hash.slice(0, 16)}…` : hash;
}

export function formatBytes(n?: number | null): string {
  if (n === null || n === undefined) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** One-line verdict transition, e.g. "supported → not_supported". */
export function formatVerdictChange(vc: VerdictChange): string {
  return `${vc.was?.replace(/_/g, " ") ?? "?"} → ${vc.now?.replace(/_/g, " ") ?? "?"}`;
}

export function reviewerStatus(vc: VerdictChange): string {
  if (vc.disputed) return "disputed";
  if (vc.human_review_required) return "human review required";
  return "unchallenged";
}

/** True when the payload carries a usable comparison (not the empty object
 *  returned for a first audit). */
export function hasComparison(data: CompareData | null | undefined): boolean {
  return !!data?.has_comparison && !!data.comparison
    && Object.keys(data.comparison).length > 0;
}
