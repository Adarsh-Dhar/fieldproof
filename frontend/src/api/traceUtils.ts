// Pure helpers for the Evidence Traceability Explorer.
import type { DanglingRef, TraceData, TraceLink, TraceNode } from "./client";

export const NODE_KINDS = [
  "file", "page", "observation", "survey", "weather",
  "geo", "geo_feature", "claim", "finding", "challenge", "review", "action",
  "human_review_event", "evidence_request", "evidence_request_event",
  "external_evidence_reference",
] as const;

export const KIND_LABELS: Record<string, string> = {
  file: "Source file",
  page: "Report page",
  observation: "Observation",
  survey: "Survey",
  weather: "Weather record",
  geo: "GeoJSON layer",
  geo_feature: "Geo feature",
  claim: "Claim",
  finding: "Finding",
  challenge: "Challenge",
  review: "Review",
  action: "Action",
  human_review_event: "Human review",
  evidence_request: "Evidence request",
  evidence_request_event: "Request event",
  external_evidence_reference: "External-run evidence",
};

export const REL_LABELS: Record<string, string> = {
  stored_in: "stored in",
  extracted_from: "extracted from",
  verdict_cites_for: "verdict cites (supporting)",
  verdict_cites_against: "verdict cites (against)",
  cites: "cites",
  about: "about",
  belongs_to: "belongs to",
  part_of: "part of",
  reviews: "reviews",
  questions: "questions",
  remediates: "remediates",
  reviews_finding: "human review of finding",
  updates: "updates request",
  fulfilled_with: "fulfilled with",
  reasoning_mentions:
    "mentioned in model reasoning — not a structured citation",
};

export function nodeIndex(trace: TraceData | null): Map<string, TraceNode> {
  const m = new Map<string, TraceNode>();
  for (const n of trace?.nodes ?? []) m.set(n.id, n);
  return m;
}

export function filterNodes(
  trace: TraceData | null,
  query: string,
  kind: string,
): TraceNode[] {
  const q = query.trim().toLowerCase();
  return (trace?.nodes ?? []).filter((n) => {
    if (kind && n.kind !== kind) return false;
    if (!q) return true;
    return n.id.toLowerCase().includes(q)
      || (n.label ?? "").toLowerCase().includes(q);
  });
}

export interface LinkView {
  link: TraceLink;
  /** The other endpoint's node id (may be unresolved). */
  other: string;
  direction: "out" | "in";
}

/** All links touching a node, split by direction. */
export function linksFor(
  nodeId: string, links: TraceLink[],
): { out: LinkView[]; into: LinkView[] } {
  const out: LinkView[] = [];
  const into: LinkView[] = [];
  for (const l of links) {
    if (l.from === nodeId) out.push({ link: l, other: l.to, direction: "out" });
    else if (l.to === nodeId) into.push({ link: l, other: l.from, direction: "in" });
  }
  return { out, into };
}

/** Dangling references that involve a node (as source or missing target). */
export function danglingFor(nodeId: string, dangling: DanglingRef[]): DanglingRef[] {
  return dangling.filter((d) => d.from === nodeId || d.ref === nodeId);
}

/** Provenance triple for records that carry source file/row/hash. */
export function provenanceOf(node: TraceNode | undefined | null) {
  if (!node) return null;
  const file = node.source_file;
  const row = node.source_row;
  const sha = node.file_sha256;
  if (file == null && row == null && sha == null) return null;
  return { file, row, sha, hashVerified: node.hash_verified };
}

/** Short severity/verdict badge text for list rows, if any. */
export function nodeBadge(node: TraceNode): string {
  if (node.kind === "claim" && node.verdict) return node.verdict;
  if (node.kind === "finding") return node.severity ?? "";
  if (node.kind === "action") return node.priority ?? "";
  if (node.kind === "review" || node.kind === "challenge") return node.result ?? "";
  if (node.kind === "human_review_event") return node.decision ?? "";
  if (node.kind === "evidence_request") return node.status ?? "";
  return "";
}
