// Pure helpers for the Audit Overview dashboard — kept separate from the
// page so they can be unit-tested without rendering.
import type { DashboardData, DashboardProject, DashboardRun } from "./client";

export const SEVERITY_ORDER = ["critical", "high", "medium", "low"] as const;

export interface SeverityEntry {
  key: string;
  label: string;
  count: number;
}

export function severityEntries(counts: Record<string, number> = {}): SeverityEntry[] {
  return SEVERITY_ORDER.map((key) => ({
    key,
    label: key[0].toUpperCase() + key.slice(1),
    count: counts[key] ?? 0,
  }));
}

export function severityTotal(counts: Record<string, number> = {}): number {
  return severityEntries(counts).reduce((n, e) => n + e.count, 0);
}

/** Newest first; runs without any timestamp sort last, stably. */
export function sortRecentRuns(runs: DashboardRun[] = []): DashboardRun[] {
  return [...runs].sort((a, b) => {
    const ta = a.started_at ?? a.created_at ?? "";
    const tb = b.started_at ?? b.created_at ?? "";
    if (ta === tb) return 0;
    if (!ta) return 1;
    if (!tb) return -1;
    return ta < tb ? 1 : -1;
  });
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

export function runStatusLabel(run?: DashboardRun | null): string {
  if (!run) return "No audits yet";
  return run.status.replace(/_/g, " ");
}

export function projectLocation(p: DashboardProject): string {
  if (p.lat == null || p.lon == null) return "Location not recorded";
  return `${p.lat}, ${p.lon}`;
}

export function isEmptyDashboard(data?: DashboardData | null): boolean {
  return !data || data.projects.length === 0;
}

export interface MetricCardModel {
  key: string;
  label: string;
  value: number;
}

/** The six headline metric cards, in display order. */
export function metricCards(data?: DashboardData | null): MetricCardModel[] {
  const s = data?.summary;
  if (!s) return [];
  return [
    { key: "projects", label: "Projects", value: s.projects },
    { key: "total_audits", label: "Total audit runs", value: s.total_audits },
    { key: "completed_audits", label: "Completed audits", value: s.completed_audits },
    { key: "awaiting_approval", label: "Awaiting approval", value: s.awaiting_approval },
    { key: "latest_findings", label: "Findings", value: s.latest_findings },
    { key: "pending_reviews", label: "Pending reviews", value: s.pending_reviews },
    { key: "open_evidence_requests", label: "Open evidence requests",
      value: s.open_evidence_requests },
    { key: "pending_reaudits", label: "Pending re-audits",
      value: s.pending_reaudits ?? 0 },
  ];
}

/** Severity bar widths as percentages of the largest bucket (min 0). */
export function severityBarPercents(counts: Record<string, number> = {}): Record<string, number> {
  const max = Math.max(0, ...severityEntries(counts).map((e) => e.count));
  if (max === 0) return {};
  const out: Record<string, number> = {};
  for (const e of severityEntries(counts)) out[e.key] = (e.count / max) * 100;
  return out;
}

/** Where a project card click should navigate. */
export const PROJECT_OPEN_ROUTE = "/projects";
