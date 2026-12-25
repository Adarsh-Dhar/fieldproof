import { describe, it, expect } from "vitest";
import {
  canFulfilRequest, canSubmitReview, dataForRun, decisionState,
  emptyReviewForm, errorMessage, filterQueue, isValidDecision,
  parseEvidenceIds, queueItems, requestEvents, requestStatusLabel,
  resolveEligible, reviewStateLabel, summarizeWorkbench, toggleEvidenceId,
  workbenchHref,
} from "./reviewUtils";
import { ApiError } from "./client";
import type {
  EvidenceRequest, Finding, FindingDiff, HumanReviewEvent,
  ReviewWorkbenchData,
} from "./client";

function finding(id: string, over: Partial<Finding> = {}): Finding {
  return { id, node: "timing", rule: "NBW-WALK-START", subject: "SV-1",
           severity: "high", status: "failed", message: `msg ${id}`,
           evidence: [], ...over };
}

function diff(id: string, over: Partial<FindingDiff> = {}): FindingDiff {
  return {
    finding_id: id, outcome: "requires_review", node: "claim",
    rule: "CLAIM-Q", subject: "C01", severity: "medium",
    message: `diff ${id}`, previous_run: "prev", current_run: "cur",
    previous_finding: finding(id, { node: "claim" }), current_finding: null,
    evidence: [], changed_evidence_files: [], action_type: "",
    action_status: "", closing_test: "", reason: "AI-only",
    ...over,
  };
}

function wb(over: Partial<ReviewWorkbenchData> = {}): ReviewWorkbenchData {
  return {
    run_id: "run1", project: "p", locked: false,
    approval: { decision: "pending" },
    findings: [finding("F-1"), finding("F-2", { severity: "low" })],
    actions: [], claims: [], latest_reviews: {}, review_events: [],
    evidence_requests: [], dispositions: {}, has_comparison: true,
    comparison: {}, baseline: undefined,
    pending_comparison: [diff("F-old")],
    claims_requiring_review: [],
    summary: { awaiting_review: 3, confirmed: 1, disputed: 2,
               not_applicable: 0, resolved: 1, evidence_requests_open: 1,
               comparison_requires_review: 1 },
    evidence_manifest_sha256: "abc",
    ...over,
  };
}

function event(fid: string, decision: string): HumanReviewEvent {
  return { event_id: `e-${fid}-${decision}`, finding_id: fid, run_id: "run1",
           reviewer: "Sam", declared_role: "ecologist",
           decision, rationale: "because", evidence_ids: [],
           timestamp: "2026-01-01T00:00:00Z" };
}

describe("summarizeWorkbench", () => {
  it("returns backend summary counts", () => {
    const s = summarizeWorkbench(wb());
    expect(s.awaiting_review).toBe(3);
    expect(s.confirmed).toBe(1);
    expect(s.disputed).toBe(2);
    expect(s.evidence_requests_open).toBe(1);
    expect(s.comparison_requires_review).toBe(1);
  });

  it("derives counts from latest reviews when summary missing", () => {
    const d = wb({ summary: undefined as any,
      latest_reviews: { "F-1": event("F-1", "confirm"),
                        "F-2": event("F-2", "dispute") },
      evidence_requests: [{ id: "r1", finding_id: "F-1",
        request_type: "other", description: "d", reviewer: "s",
        created_at: "t", status: "open" } as EvidenceRequest],
      pending_comparison: [diff("F-a"), diff("F-b")] });
    const s = summarizeWorkbench(d);
    expect(s.confirmed).toBe(1);
    expect(s.disputed).toBe(1);
    expect(s.evidence_requests_open).toBe(1);
    expect(s.comparison_requires_review).toBe(2);
  });

  it("returns zeros for missing data", () => {
    expect(summarizeWorkbench(null).awaiting_review).toBe(0);
  });
});

describe("queueItems + filterQueue", () => {
  it("combines findings and pending comparison items", () => {
    const items = queueItems(wb());
    expect(items.map((i) => i.id)).toEqual(["F-1", "F-2", "F-old"]);
    expect(items[2].kind).toBe("comparison");
  });

  it("filters by severity, decision state and search", () => {
    const data = wb({ latest_reviews: { "F-1": event("F-1", "confirm") } });
    const items = queueItems(data);
    expect(filterQueue(items, data.latest_reviews,
      { severity: "high" }).map((i) => i.id)).toEqual(["F-1"]);
    expect(filterQueue(items, data.latest_reviews,
      { severity: "medium" }).map((i) => i.id)).toEqual(["F-old"]);
    expect(filterQueue(items, data.latest_reviews,
      { state: "confirm" }).map((i) => i.id)).toEqual(["F-1"]);
    expect(filterQueue(items, data.latest_reviews,
      { state: "awaiting" }).map((i) => i.id)).toEqual(["F-2", "F-old"]);
    expect(filterQueue(items, data.latest_reviews,
      { query: "sv-1" })).toHaveLength(2);
    expect(filterQueue(items, data.latest_reviews,
      { query: "F-old" }).map((i) => i.id)).toEqual(["F-old"]);
    expect(filterQueue(items, data.latest_reviews,
      { query: "nomatch" })).toHaveLength(0);
  });
});

describe("decision validation", () => {
  const base = { ...emptyReviewForm(), reviewer: "Sam",
                 acknowledge: true };

  it("accepts a valid confirm", () => {
    expect(canSubmitReview({ ...base, decision: "confirm" }).ok).toBe(true);
  });

  it("rejects invalid decision, missing reviewer, missing ack", () => {
    expect(canSubmitReview({ ...base, decision: "maybe" }).ok).toBe(false);
    expect(canSubmitReview({ ...base, reviewer: "  " }).ok).toBe(false);
    expect(canSubmitReview({ ...base, acknowledge: false }).ok).toBe(false);
  });

  it("requires substantive rationale for dispute/n-a/resolve", () => {
    for (const d of ["dispute", "not_applicable", "resolve"]) {
      const r = canSubmitReview({ ...base, decision: d,
        rationale: "short", evidence_ids: ["EV-1"] },
        { resolveEligible: true });
      expect(r.ok).toBe(false);
      expect(r.errors.join(" ")).toContain("rationale");
    }
  });

  it("resolve requires eligibility and evidence", () => {
    const form = { ...base, decision: "resolve",
                   rationale: "a long enough justification",
                   evidence_ids: [] };
    expect(canSubmitReview(form, { resolveEligible: true }).ok).toBe(false);
    const withEv = { ...form, evidence_ids: ["EV-1"] };
    expect(canSubmitReview(withEv, { resolveEligible: false }).ok).toBe(false);
    expect(canSubmitReview(withEv, { resolveEligible: true }).ok).toBe(true);
  });

  it("validates decision values", () => {
    expect(isValidDecision("confirm")).toBe(true);
    expect(isValidDecision("resolve")).toBe(true);
    expect(isValidDecision("accept")).toBe(false);
  });
});

describe("evidence selection", () => {
  it("parses comma/space separated ids and dedupes", () => {
    expect(parseEvidenceIds("EV-1, EV-2\nEV-1  P3")).toEqual(
      ["EV-1", "EV-2", "P3"]);
    expect(parseEvidenceIds("  ")).toEqual([]);
  });

  it("toggles evidence ids", () => {
    expect(toggleEvidenceId(["a"], "b")).toEqual(["a", "b"]);
    expect(toggleEvidenceId(["a", "b"], "a")).toEqual(["b"]);
  });
});

describe("review state labels", () => {
  it("labels each decision state", () => {
    expect(decisionState("F-1", {})).toBe("awaiting");
    expect(decisionState("F-1", { "F-1": event("F-1", "dispute") }))
      .toBe("dispute");
    expect(reviewStateLabel("awaiting")).toBe("Awaiting review");
    expect(reviewStateLabel("not_applicable")).toBe("Not applicable");
    expect(reviewStateLabel("resolve")).toBe("Resolved by reviewer");
  });
});

describe("request status transitions", () => {
  const req = (status: string): EvidenceRequest => ({
    id: "r1", finding_id: "F-1", request_type: "other",
    description: "d", reviewer: "s", created_at: "t", status,
  });

  it("only open requests can be fulfilled", () => {
    expect(canFulfilRequest(req("open"))).toBe(true);
    expect(canFulfilRequest(req("fulfilled"))).toBe(false);
    expect(canFulfilRequest(null)).toBe(false);
    expect(requestStatusLabel("open")).toBe("Open");
    expect(requestStatusLabel("fulfilled")).toBe("Fulfilled");
  });

  it("returns request event history", () => {
    const r = { ...req("fulfilled"),
      events: [{ event_id: "e1", request_id: "r1", event: "created",
                 timestamp: "t" }] };
    expect(requestEvents(r)).toHaveLength(1);
    expect(requestEvents(req("open"))).toEqual([]);
  });
});

describe("resolve eligibility", () => {
  it("accepts an AI-only requires_review disappearance", () => {
    expect(resolveEligible(diff("F-1"))).toBe(true);
  });

  it("rejects deterministic, still-present, unverified and resolved", () => {
    expect(resolveEligible(diff("F-1", { node: "timing" }))).toBe(false);
    expect(resolveEligible(diff("F-1",
      { current_finding: finding("F-1") }))).toBe(false);
    expect(resolveEligible(diff("F-1", { outcome: "unverified" }))).toBe(false);
    expect(resolveEligible(diff("F-1", { outcome: "resolved" }))).toBe(false);
    expect(resolveEligible(null)).toBe(false);
  });
});

describe("run switching", () => {
  it("drops workbench data fetched for a different run", () => {
    const d = wb({ run_id: "run1" });
    expect(dataForRun(d, "run1")).toBe(d);
    expect(dataForRun(d, "run2")).toBeNull();
    expect(dataForRun(null, "run1")).toBeNull();
  });

  it("builds workbench deep links", () => {
    expect(workbenchHref("r1", { finding: "F-1" }))
      .toBe("/workbench?run=r1&finding=F-1");
    expect(workbenchHref("r1", { claim: "C01" }))
      .toBe("/workbench?run=r1&claim=C01");
    expect(workbenchHref("r1")).toBe("/workbench?run=r1");
  });
});

describe("error messages", () => {
  it("prefers ApiError messages and stringifies others", () => {
    expect(errorMessage(new ApiError(409, "LOCKED", "audit is locked")))
      .toBe("audit is locked");
    expect(errorMessage(new Error("boom"))).toBe("boom");
    expect(errorMessage("plain")).toBe("plain");
    expect(errorMessage(undefined)).toBe("Unexpected error");
  });
});
