import { describe, it, expect } from "vitest";
import {
  featuresOf, layerCounts, mapBounds, findingsForFeature,
  observationFlagged, habitatColor, displayName, LAYER_DEFS,
} from "./mapUtils";
import type { Finding, MapData } from "./client";

const empty = { type: "FeatureCollection" as const, features: [] };

function point(lon: number, lat: number, props: Record<string, any> = {}) {
  return {
    type: "Feature" as const,
    geometry: { type: "Point", coordinates: [lon, lat] },
    properties: props,
  };
}

function polygon(coords: number[][], props: Record<string, any> = {}) {
  return {
    type: "Feature" as const,
    geometry: { type: "Polygon", coordinates: [coords] },
    properties: props,
  };
}

function baseMap(over: Partial<MapData> = {}): MapData {
  return {
    run_id: "r1", project: "p1", crs: "EPSG:4326", manifest_sha256: "abc",
    layers: {
      boundary: { type: "FeatureCollection", features: [
        polygon([[-1.6, 51.9], [-1.4, 51.9], [-1.4, 52.1], [-1.6, 52.1], [-1.6, 51.9]],
                { name: "site" })] },
      habitats: { type: "FeatureCollection", features: [
        polygon([[-1.55, 51.95], [-1.5, 51.95], [-1.5, 52.0], [-1.55, 52.0], [-1.55, 51.95]],
                { habitat_id: "H1", habitat: "Neutral grassland" }),
        polygon([[-1.52, 52.0], [-1.48, 52.0], [-1.48, 52.05], [-1.52, 52.05], [-1.52, 52.0]],
                { habitat_id: "H2", habitat: "Pond" }),
      ] },
      planned_route: empty,
      survey_tracks: empty,
      observations: { type: "FeatureCollection", features: [
        point(-1.5001, 52.0001, { id: "OBS-1", species: "Pipistrellus pipistrellus" }),
        point(-1.49, 52.02, { id: "OBS-2", common_name: "Common pipistrelle" }),
      ] },
      coverage_gaps: empty,
    },
    unlocated_observations: [],
    related_findings: [],
    warnings: [],
    ...over,
  };
}

describe("layer bookkeeping", () => {
  it("counts features per layer", () => {
    const c = layerCounts(baseMap());
    expect(c.boundary).toBe(1);
    expect(c.habitats).toBe(2);
    expect(c.observations).toBe(2);
    expect(c.coverage_gaps).toBe(0);
    expect(Object.keys(c).sort()).toEqual(LAYER_DEFS.map((d) => d.key).sort());
  });

  it("handles missing and malformed layers without crashing", () => {
    const m = baseMap();
    (m.layers as any).habitats = { type: "FeatureCollection", features: "bad" };
    (m.layers as any).boundary = null;
    expect(featuresOf(m.layers.habitats)).toEqual([]);
    expect(featuresOf(m.layers.boundary)).toEqual([]);
    expect(layerCounts(m).habitats).toBe(0);
    expect(mapBounds(m)).not.toBeNull(); // observations still give bounds
  });
});

describe("mapBounds", () => {
  it("returns a padded lon/lat bounding box", () => {
    const b = mapBounds(baseMap())!;
    expect(b.west).toBeLessThan(-1.6);
    expect(b.east).toBeGreaterThan(-1.48);
    expect(b.south).toBeLessThan(51.9);
    expect(b.north).toBeGreaterThan(52.05);
  });

  it("ignores projected-metre coordinates that are not plausible lon/lat", () => {
    const m = baseMap();
    m.layers.coverage_gaps = { type: "FeatureCollection", features: [
      { type: "Feature",
        geometry: { type: "Polygon", coordinates: [[[400000, 5700000], [400100, 5700000], [400100, 5700100], [400000, 5700000]]] },
        properties: {} }] };
    const b = mapBounds(m)!;
    // UTM coords (~500000, ~5700000) must not blow the bounds up
    expect(b.east).toBeLessThan(0);
    expect(b.north).toBeLessThan(60);
  });

  it("returns null for an empty payload", () => {
    expect(mapBounds(null)).toBeNull();
    const m = baseMap();
    for (const k of Object.keys(m.layers) as (keyof MapData["layers"])[]) {
      m.layers[k] = empty;
    }
    expect(mapBounds(m)).toBeNull();
  });
});

describe("feature↔finding association", () => {
  const findings: Finding[] = [
    { id: "F-1", node: "coverage", rule: "GEO-ROUTE-DISCREPANCY", subject: "planned_route[0]",
      severity: "medium", status: "open", message: "gap", evidence: ["GEO-planned_route"] },
    { id: "F-2", node: "integrity", rule: "INT-REF", subject: "OBS-2",
      severity: "high", status: "open", message: "bad survey ref", evidence: ["observations.csv"] },
  ];

  it("links a finding by embedded finding_id", () => {
    const f = point(-1.5, 52.0, { finding_id: "F-1", kind: "route_discrepancy" });
    expect(findingsForFeature(f, findings).map((x) => x.id)).toEqual(["F-1"]);
  });

  it("links an observation to findings via its id in subject/evidence", () => {
    const obs = point(-1.49, 52.02, { id: "OBS-2" });
    expect(findingsForFeature(obs, findings).map((x) => x.id)).toEqual(["F-2"]);
    expect(observationFlagged(obs, findings)).toBe(true);
    const clean = point(-1.5001, 52.0001, { id: "OBS-1" });
    expect(observationFlagged(clean, findings)).toBe(false);
  });

  it("uses related_findings id lists embedded by the backend", () => {
    const f = point(-1.5, 52.0, { related_findings: ["F-2"] });
    expect(findingsForFeature(f, findings).map((x) => x.id)).toEqual(["F-2"]);
  });
});

describe("display helpers", () => {
  it("habitatColor is deterministic per feature", () => {
    const a = polygon([], { habitat_id: "H1" });
    const b = polygon([], { habitat_id: "H1" });
    const c = polygon([], { habitat_id: "H2" });
    expect(habitatColor(a)).toBe(habitatColor(b));
    expect(habitatColor(a)).not.toBe(habitatColor(c));
    expect(habitatColor(a)).toMatch(/^#[0-9a-f]{6}$/);
  });

  it("displayName prefers common name then species for observations", () => {
    expect(displayName(point(0, 0, { common_name: "Common pipistrelle" }), "observations"))
      .toBe("Common pipistrelle");
    expect(displayName(point(0, 0, { species: "Pipistrellus pipistrellus" }), "observations"))
      .toBe("Pipistrellus pipistrellus");
    expect(displayName(point(0, 0, { habitat_id: "H3", habitat: "Woodland" }), "habitats"))
      .toBe("H3");
  });
});
