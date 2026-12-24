import { describe, it, expect } from "vitest";
import {
  filterNodes, linksFor, danglingFor, nodeIndex, nodeBadge,
  provenanceOf, KIND_LABELS, REL_LABELS,
} from "./traceUtils";
import type { TraceData, TraceLink, TraceNode } from "./client";

const nodes: TraceNode[] = [
  { id: "file:observations.csv", kind: "file", label: "observations.csv" },
  { id: "OBS-3", kind: "observation", label: "OBS-3 Brown long-eared bat",
    source_file: "observations.csv", source_row: 4,
    file_sha256: "abc", hash_verified: true },
  { id: "SV-1", kind: "survey", label: "SV-1 2026-12-12" },
  { id: "C01", kind: "claim", label: "Willowmere Meadow survey",
    verdict: "not_supported" },
  { id: "F-1", kind: "finding", label: "bad thing", severity: "high",
    rule: "INT-REF", subject: "OBS-3" },
];

const links: TraceLink[] = [
  { from: "OBS-3", to: "file:observations.csv", rel: "stored_in" },
  { from: "OBS-3", to: "SV-99", rel: "belongs_to", missing: true },
  { from: "F-1", to: "OBS-3", rel: "cites" },
  { from: "F-1", to: "GEO-habitats:2", rel: "about" },
  { from: "C01", to: "DOC-p1", rel: "extracted_from" },
];

const dangling = [
  { from: "OBS-3", ref: "SV-99", rel: "belongs_to",
    reason: "survey not present" },
  { from: "C01", ref: "DOC-p9", rel: "extracted_from" },
];

const trace: TraceData = {
  run_id: "r1", project: "p1", manifest_sha256: "m",
  nodes, links, dangling,
  stats: { files: 1, claims: 1, findings: 1, links: 5, dangling: 2 },
};

describe("node index and filtering", () => {
  it("indexes nodes by id", () => {
    const idx = nodeIndex(trace);
    expect(idx.get("OBS-3")?.kind).toBe("observation");
    expect(idx.size).toBe(nodes.length);
  });

  it("filters by kind and query", () => {
    expect(filterNodes(trace, "", "finding").map((n) => n.id)).toEqual(["F-1"]);
    expect(filterNodes(trace, "pipistrelle", "")).toEqual([]);
    expect(filterNodes(trace, "obs-3", "").map((n) => n.id)).toEqual(["OBS-3"]);
    expect(filterNodes(trace, "long-eared", "").map((n) => n.id)).toEqual(["OBS-3"]);
    expect(filterNodes(null, "", "")).toEqual([]);
  });
});

describe("linksFor", () => {
  it("splits outgoing and incoming links", () => {
    const { out, into } = linksFor("OBS-3", links);
    expect(out.map((l) => l.link.rel).sort()).toEqual(["belongs_to", "stored_in"]);
    expect(into.map((l) => l.link.from)).toEqual(["F-1"]);
    expect(into[0].other).toBe("F-1");
  });

  it("keeps unresolved targets so the UI can flag them", () => {
    const { out } = linksFor("OBS-3", links);
    const miss = out.find((l) => l.other === "SV-99")!;
    expect(miss.link.missing).toBe(true);
  });

  it("returns empty for unknown nodes", () => {
    expect(linksFor("NOPE", links)).toEqual({ out: [], into: [] });
  });
});

describe("dangling references", () => {
  it("finds refs where the node is source or target", () => {
    expect(danglingFor("OBS-3", dangling)).toHaveLength(1);
    expect(danglingFor("DOC-p9", dangling)).toHaveLength(1);
    expect(danglingFor("SV-1", dangling)).toHaveLength(0);
  });
});

describe("provenance and badges", () => {
  it("extracts file/row/hash provenance", () => {
    const p = provenanceOf(nodes[1])!;
    expect(p.file).toBe("observations.csv");
    expect(p.row).toBe(4);
    expect(p.sha).toBe("abc");
    expect(p.hashVerified).toBe(true);
    expect(provenanceOf(nodes[3])).toBeNull(); // claim has no file provenance
  });

  it("picks a meaningful badge per kind", () => {
    expect(nodeBadge(nodes[3])).toBe("not_supported");
    expect(nodeBadge(nodes[4])).toBe("high");
    expect(nodeBadge(nodes[0])).toBe("");
  });

  it("has labels for every node kind and relation", () => {
    for (const k of ["file", "page", "observation", "survey", "weather",
                     "geo", "geo_feature", "claim", "finding", "challenge",
                     "review", "action"]) {
      expect(KIND_LABELS[k], k).toBeTruthy();
    }
    for (const r of ["stored_in", "extracted_from", "verdict_cites_for",
                     "verdict_cites_against", "cites", "about", "belongs_to",
                     "part_of", "reviews", "questions", "remediates"]) {
      expect(REL_LABELS[r], r).toBeTruthy();
    }
  });
});
