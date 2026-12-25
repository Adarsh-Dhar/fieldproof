import { describe, it, expect } from "vitest";
import {
  outcomeLabel, outcomeBadgeValue, summarize, isEmptyComparison,
  fileChangeType, findingHref, shortHash, formatBytes,
  formatVerdictChange, reviewerStatus, hasComparison, diffsByOutcome,
} from "./compareUtils";
import type { CompareData, FindingDiff, RunComparison } from "./client";

function diff(over: Partial<FindingDiff> = {}): FindingDiff {
  return {
    finding_id: "F-1", outcome: "resolved", node: "timing",
    rule: "NBW-WALK-START", subject: "SV-1", severity: "high",
    message: "walk too early", previous_run: "prev", current_run: null,
    previous_finding: null, current_finding: null, evidence: ["EV-1"],
    changed_evidence_files: [], action_type: "correct_timing",
    action_status: "proposed", closing_test: "timing check passes",
    closing_test_result: "passed", reason: "check re-ran clean",
    link_run: "prev", link_finding: "F-1",
    ...over,
  };
}

function cmp(over: Partial<RunComparison> = {}): RunComparison {
  return {
    previous_run: "prev", previous_decision: "approve",
    resolved: [], still_open: [], new: [], unverified: [],
    requires_review: [], disputed: [], changed_files: [],
    verdict_changes: [], action_outcomes: [],
    finding_diffs: [diff()],
    ...over,
  };
}

describe("outcome labels", () => {
  it("labels every supported outcome", () => {
    expect(outcomeLabel("resolved")).toBe("Resolved");
    expect(outcomeLabel("still_open")).toBe("Still open");
    expect(outcomeLabel("new")).toBe("New");
    expect(outcomeLabel("requires_review")).toBe("Requires review");
    expect(outcomeLabel("unverified")).toBe("Unverified");
  });
  it("falls back for unknown outcomes", () => {
    expect(outcomeLabel("something_else")).toBe("something else");
  });
  it("maps outcomes to badge values", () => {
    expect(outcomeBadgeValue("resolved")).toBe("passed");
    expect(outcomeBadgeValue("still_open")).toBe("failed");
    expect(outcomeBadgeValue("new")).toBe("new");
    expect(outcomeBadgeValue("requires_review")).toBe("review_required");
    expect(outcomeBadgeValue("unverified")).toBe("unknown");
  });
});

describe("summarize", () => {
  it("counts outcomes from structured diffs", () => {
    const s = summarize(cmp({
      finding_diffs: [
        diff({ outcome: "resolved" }),
        diff({ outcome: "resolved", finding_id: "F-2" }),
        diff({ outcome: "still_open", finding_id: "F-3" }),
        diff({ outcome: "new", finding_id: "F-4" }),
        diff({ outcome: "requires_review", finding_id: "F-5" }),
        diff({ outcome: "unverified", finding_id: "F-6" }),
      ],
      disputed: ["C01"], changed_files: ["a.csv"],
    }));
    expect(s).toEqual({ resolved: 2, still_open: 1, new: 1,
      requires_review: 1, unverified: 1, not_applicable: 0,
      disputed: 1, changed_files: 1 });
  });
  it("falls back to legacy string arrays without diffs", () => {
    const s = summarize(cmp({
      finding_diffs: undefined,
      resolved: ["a", "b"], still_open: ["c"], new: ["d"],
      requires_review: ["e"], unverified: ["f"],
    }));
    expect(s.resolved).toBe(2);
    expect(s.still_open).toBe(1);
    expect(s.new).toBe(1);
    expect(s.requires_review).toBe(1);
    expect(s.unverified).toBe(1);
  });
  it("handles missing comparison", () => {
    expect(summarize(null).resolved).toBe(0);
    expect(summarize(undefined).changed_files).toBe(0);
  });
});

describe("isEmptyComparison", () => {
  it("detects an empty comparison", () => {
    expect(isEmptyComparison(cmp({
      finding_diffs: [], resolved: [], verdict_changes: [],
      changed_files: [], disputed: [],
    }))).toBe(true);
    expect(isEmptyComparison(null)).toBe(true);
  });
  it("detects a populated comparison", () => {
    expect(isEmptyComparison(cmp())).toBe(false);
  });
});

describe("fileChangeType", () => {
  const base = { filename: "f", previous_sha256: null,
    current_sha256: null, previous_bytes: null, current_bytes: null };
  it("uses backend change_type when present", () => {
    expect(fileChangeType({ ...base, change_type: "added" })).toBe("added");
    expect(fileChangeType({ ...base, change_type: "removed" })).toBe("removed");
    expect(fileChangeType({ ...base, change_type: "modified" }))
      .toBe("modified");
  });
  it("infers from hashes when change_type missing", () => {
    expect(fileChangeType({ ...base, change_type: "", current_sha256: "x" }))
      .toBe("added");
    expect(fileChangeType({ ...base, change_type: "", previous_sha256: "x" }))
      .toBe("removed");
    expect(fileChangeType({ ...base, change_type: "",
      previous_sha256: "x", current_sha256: "y" })).toBe("modified");
  });
});

describe("findingHref", () => {
  it("links a resolved finding to the previous run", () => {
    expect(findingHref(diff({ outcome: "resolved", link_run: "prev-run",
      link_finding: "F-res" })))
      .toBe("/findings?run=prev-run&finding=F-res");
  });
  it("links a new finding to the current run", () => {
    expect(findingHref(diff({ outcome: "new", previous_run: null,
      current_run: "cur-run", link_run: "cur-run", link_finding: undefined,
      finding_id: "F-new" })))
      .toBe("/findings?run=cur-run&finding=F-new");
  });
  it("falls back to run fields when link_run absent", () => {
    const d = diff({ link_run: undefined, link_finding: undefined,
      previous_run: "p", current_run: null });
    expect(findingHref(d)).toBe("/findings?run=p&finding=F-1");
  });
});

describe("formatting helpers", () => {
  it("shortens hashes", () => {
    expect(shortHash("abcdef0123456789ffff")).toBe("abcdef0123456789…");
    expect(shortHash("abc")).toBe("abc");
    expect(shortHash(null)).toBe("—");
    expect(shortHash("")).toBe("—");
  });
  it("formats bytes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(formatBytes(null)).toBe("—");
  });
  it("formats verdict changes", () => {
    expect(formatVerdictChange({ claim: "C01", was: "supported",
      now: "not_supported" })).toBe("supported → not supported");
  });
  it("derives reviewer status", () => {
    expect(reviewerStatus({ claim: "C", was: "a", now: "b",
      disputed: true })).toBe("disputed");
    expect(reviewerStatus({ claim: "C", was: "a", now: "b",
      human_review_required: true })).toBe("human review required");
    expect(reviewerStatus({ claim: "C", was: "a", now: "b" }))
      .toBe("unchallenged");
  });
  it("filters diffs by outcome", () => {
    const c = cmp({ finding_diffs: [diff({ outcome: "new" }),
      diff({ outcome: "resolved", finding_id: "F-2" })] });
    expect(diffsByOutcome(c, "new").map((d) => d.finding_id)).toEqual(["F-1"]);
    expect(diffsByOutcome(c, "resolved").map((d) => d.finding_id))
      .toEqual(["F-2"]);
  });
});

describe("hasComparison", () => {
  it("is false for the empty-comparison payload", () => {
    const data: CompareData = { run_id: "r", project: "p",
      has_comparison: false, comparison: {} };
    expect(hasComparison(data)).toBe(false);
    expect(hasComparison(null)).toBe(false);
  });
  it("is true when a comparison exists", () => {
    const data: CompareData = { run_id: "r", project: "p",
      has_comparison: true, comparison: cmp() };
    expect(hasComparison(data)).toBe(true);
  });
});
