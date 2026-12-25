// Pure helpers for the Ecologist Review Workbench — kept UI-free so they can
// be unit-tested without rendering. Mirrors backend rules; the API remains
// the authority.
import type {
  EvidenceRequest, Finding, FindingDiff, HumanReviewEvent,
  ReviewDecision, ReviewSummary, ReviewWorkbenchData,
} from "./client";

/** Finding nodes produced by deterministic checks — these can never be
 *  manually resolved or dispositioned by a reviewer. */
export const DETERMINISTIC_NODES = new Set(
  ["coverage", "timing", "methodology", "integrity"]);

export const REVIEW_DECISIONS: ReviewDecision[] =
  ["confirm", "dispute", "not_applicable", "resolve"];

export function isValidDecision(d: string): d is ReviewDecision {
  return (REVIEW_DECISIONS as string[]).includes(d);
}

export type ReviewState = "awaiting" | ReviewDecision;

/** Latest recorded human decision for a finding, or "awaiting". */
export function decisionState(
  findingId: string,
  latest: Record<string, HumanReviewEvent> | null | undefined,
): ReviewState {
  const d = latest?.[findingId]?.decision;
  return isValidDecision(String(d)) ? (d as ReviewDecision) : "awaiting";
}

export function reviewStateLabel(state: string): string {
  switch (state) {
    case "awaiting": return "Awaiting review";
    case "confirm": return "Confirmed";
    case "dispute": return "Disputed";
    case "not_applicable": return "Not applicable";
    case "resolve": return "Resolved by reviewer";
    default: return state.replace(/_/g, " ");
  }
}

export interface ReviewSummaryCounts extends ReviewSummary {}

const EMPTY_SUMMARY: ReviewSummary = {
  awaiting_review: 0, confirmed: 0, disputed: 0, not_applicable: 0,
  resolved: 0, evidence_requests_open: 0, comparison_requires_review: 0,
};

/** Summary counters for the workbench header. Falls back to deriving counts
 *  from latest reviews when the backend summary is absent. */
export function summarizeWorkbench(
  data: ReviewWorkbenchData | null | undefined,
): ReviewSummary {
  if (!data) return { ...EMPTY_SUMMARY };
  if (data.summary) return { ...data.summary };
  const s = { ...EMPTY_SUMMARY };
  for (const e of Object.values(data.latest_reviews ?? {})) {
    const d = String(e?.decision ?? "");
    if (d === "confirm") s.confirmed += 1;
    else if (d === "dispute") s.disputed += 1;
    else if (d === "not_applicable") s.not_applicable += 1;
    else if (d === "resolve") s.resolved += 1;
  }
  s.evidence_requests_open = (data.evidence_requests ?? [])
    .filter((r) => r.status === "open").length;
  s.comparison_requires_review =
    (data.pending_comparison ?? []).length;
  return s;
}

/* ---- review queue -------------------------------------------------------- */

export type QueueItem =
  | { kind: "finding"; id: string; finding: Finding }
  | { kind: "comparison"; id: string; diff: FindingDiff };

function itemFields(item: QueueItem) {
  return item.kind === "finding"
    ? { id: item.finding.id, severity: item.finding.severity,
        subject: item.finding.subject, rule: item.finding.rule,
        message: item.finding.message, node: item.finding.node }
    : { id: item.diff.finding_id, severity: item.diff.severity,
        subject: item.diff.subject, rule: item.diff.rule,
        message: item.diff.message, node: item.diff.node };
}

/** Queue = current findings + comparison items still needing disposition. */
export function queueItems(data: ReviewWorkbenchData | null | undefined): QueueItem[] {
  if (!data) return [];
  const items: QueueItem[] = (data.findings ?? []).map((f) =>
    ({ kind: "finding", id: f.id, finding: f }));
  for (const d of data.pending_comparison ?? []) {
    if (!items.some((i) => i.id === d.finding_id)) {
      items.push({ kind: "comparison", id: d.finding_id, diff: d });
    }
  }
  return items;
}

export interface QueueFilter {
  severity?: string;   // "" | "all" | critical|high|medium|low
  state?: string;      // "" | "all" | awaiting|confirm|dispute|not_applicable|resolve
  query?: string;
}

export function filterQueue(
  items: QueueItem[],
  latest: Record<string, HumanReviewEvent> | null | undefined,
  filter: QueueFilter,
): QueueItem[] {
  const q = (filter.query ?? "").trim().toLowerCase();
  const sev = filter.severity && filter.severity !== "all"
    ? filter.severity : "";
  const st = filter.state && filter.state !== "all" ? filter.state : "";
  return items.filter((item) => {
    const f = itemFields(item);
    if (sev && f.severity !== sev) return false;
    if (st && decisionState(f.id, latest) !== st) return false;
    if (q && !(f.id.toLowerCase().includes(q)
               || f.subject.toLowerCase().includes(q)
               || f.rule.toLowerCase().includes(q)
               || f.message.toLowerCase().includes(q))) return false;
    return true;
  });
}

/* ---- decision validation -------------------------------------------------- */

export interface ReviewFormState {
  decision: string;
  reviewer: string;
  declared_role: string;
  rationale: string;
  evidence_ids: string[];
  acknowledge: boolean;
}

export function emptyReviewForm(): ReviewFormState {
  return { decision: "confirm", reviewer: "", declared_role: "",
           rationale: "", evidence_ids: [], acknowledge: false };
}

const RATIONALE_REQUIRED = new Set(["dispute", "not_applicable", "resolve"]);

/** Client-side mirror of the backend validation; the API is authoritative. */
export function canSubmitReview(
  form: ReviewFormState,
  opts: { resolveEligible?: boolean; findingId?: string;
          sessionUser?: boolean } = {},
): { ok: boolean; errors: string[] } {
  const errors: string[] = [];
  if (!isValidDecision(form.decision)) {
    errors.push("Choose a valid decision.");
  }
  // Authenticated sessions derive reviewer identity server-side; only
  // service/anonymous callers must supply a name.
  if (!form.reviewer.trim() && !opts.sessionUser)
    errors.push("Reviewer name is required.");
  if (!form.acknowledge)
    errors.push("Acknowledge that this is an evidence review, not a "
                + "scientific certification.");
  if (RATIONALE_REQUIRED.has(form.decision)
      && form.rationale.trim().length < 10) {
    errors.push(`Decision '${form.decision}' requires a substantive `
                + "written rationale.");
  }
  if (form.decision === "resolve") {
    if (!opts.resolveEligible) {
      errors.push("Resolve is only available for eligible disappeared "
                  + "AI-only baseline findings.");
    }
    if (!form.evidence_ids.length) {
      errors.push("Resolve requires at least one evidence reference from "
                  + "the current audit snapshot.");
    }
  }
  for (const e of form.evidence_ids) {
    if (!e.trim()) errors.push("Evidence references must not be blank.");
  }
  return { ok: errors.length === 0, errors };
}

/* ---- evidence selection ---------------------------------------------------- */

/** Parse a free-text evidence list (comma/space/newline separated). */
export function parseEvidenceIds(text: string): string[] {
  return [...new Set(
    text.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean))];
}

export function toggleEvidenceId(ids: string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((e) => e !== id)
                         : [...ids, id];
}

/* ---- comparison resolve eligibility ---------------------------------------- */

/** A disappeared baseline finding may be resolved by a reviewer only when
 *  the comparison classifies it requires_review, it is AI-only (its node is
 *  not a deterministic check) and it is not still present. */
export function resolveEligible(diff: FindingDiff | null | undefined): boolean {
  return !!diff
    && diff.outcome === "requires_review"
    && !diff.current_finding
    && !!diff.previous_finding
    && !DETERMINISTIC_NODES.has(diff.node);
}

/* ---- evidence requests ------------------------------------------------------ */

export function requestStatusLabel(status: string): string {
  return status === "fulfilled" ? "Fulfilled" : "Open";
}

/** A request can be fulfilled exactly once, while still open. */
export function canFulfilRequest(
  req: EvidenceRequest | null | undefined,
): boolean {
  return !!req && req.status === "open";
}

export function requestEvents(
  req: EvidenceRequest | null | undefined,
): NonNullable<EvidenceRequest["events"]> {
  return req?.events ?? [];
}

/* ---- run switching ------------------------------------------------------------ */

/** Workbench payload only applies to the run it was fetched for; anything
 *  else means the selection changed and state must reset. */
export function dataForRun(
  data: ReviewWorkbenchData | null | undefined, runId: string,
): ReviewWorkbenchData | null {
  if (!data || !runId) return null;
  return data.run_id === runId ? data : null;
}

/** Deep link into the workbench for a finding (or claim) of a run. */
export function workbenchHref(
  runId: string, opts: { finding?: string; claim?: string } = {},
): string {
  const p = new URLSearchParams();
  if (runId) p.set("run", runId);
  if (opts.finding) p.set("finding", opts.finding);
  if (opts.claim) p.set("claim", opts.claim);
  const q = p.toString();
  return `/workbench${q ? `?${q}` : ""}`;
}

/** User-facing message from an API failure (ApiError or anything else). */
export function errorMessage(e: unknown): string {
  if (e instanceof Error) return e.message;
  return String(e ?? "Unexpected error");
}
