import type { ReadinessCheck, ReadinessStatus } from "../api/client";

/** Readiness display helpers — kept in a non-component module so
 *  EvidenceReadiness.tsx stays fast-refreshable (component-only exports). */

export const STATUS_LABEL: Record<ReadinessStatus, string> = {
  ready: "Ready",
  ready_with_warnings: "Ready with warnings",
  blocked: "Blocked",
};

const CATEGORY_ORDER = [
  "Project configuration",
  "Required evidence",
  "Data consistency",
  "Data diagnostics",
  "Spatial evidence",
  "File inventory",
];

export function groupChecksByCategory(checks: ReadinessCheck[]) {
  const groups = new Map<string, ReadinessCheck[]>();
  for (const c of checks) {
    const list = groups.get(c.category) ?? [];
    list.push(c);
    groups.set(c.category, list);
  }
  return [...groups.entries()].sort(
    ([a], [b]) => {
      const ia = CATEGORY_ORDER.indexOf(a);
      const ib = CATEGORY_ORDER.indexOf(b);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
}

export function corrections(checks: ReadinessCheck[]) {
  return checks.filter((c) => c.status !== "passed");
}
