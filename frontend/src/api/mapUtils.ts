// Pure helpers for the Evidence Map page: layer bookkeeping, coordinate
// sanity checks, bounds computation and feature↔finding association.
// Kept free of React/Leaflet imports so they are unit-testable in node.
import type { Finding, FeatureCollection, GeoJsonFeature, MapData } from "./client";

export const LAYER_DEFS = [
  { key: "boundary", label: "Site boundary" },
  { key: "habitats", label: "Habitat polygons" },
  { key: "planned_route", label: "Planned survey route" },
  { key: "survey_tracks", label: "Recorded survey tracks" },
  { key: "coverage_gaps", label: "Coverage review areas" },
  { key: "observations", label: "Species observations" },
] as const;

export type MapLayerKey = (typeof LAYER_DEFS)[number]["key"];

export interface Bounds {
  south: number;
  west: number;
  north: number;
  east: number;
}

/** Safely return a layer's features even if the payload is malformed. */
export function featuresOf(fc: FeatureCollection | undefined | null): GeoJsonFeature[] {
  if (!fc || !Array.isArray(fc.features)) return [];
  return fc.features.filter(
    (f) => f && f.type === "Feature" && f.geometry && typeof f.geometry === "object");
}

export function layerCounts(map: MapData | null): Record<MapLayerKey, number> {
  const out = {} as Record<MapLayerKey, number>;
  for (const { key } of LAYER_DEFS) out[key] = featuresOf(map?.layers?.[key]).length;
  return out;
}

/** Depth-first walk over a GeoJSON coordinates array. */
function walkCoords(node: any, cb: (lon: number, lat: number) => void): void {
  if (!Array.isArray(node)) return;
  const a = node[0], b = node[1];
  if (typeof a === "number" && typeof b === "number" && Number.isFinite(a) && Number.isFinite(b)) {
    cb(a, b);
    return;
  }
  for (const child of node) walkCoords(child, cb);
}

/** A coordinate pair is only treated as WGS84 when it is a plausible
 *  lon/lat — this filters out any projected-metre geometry that slipped
 *  through without a CRS tag. */
function plausibleLonLat(lon: number, lat: number): boolean {
  return lon >= -180 && lon <= 180 && lat >= -90 && lat <= 90;
}

/** Bounding box (south, west, north, east) over all layers, or null. */
export function mapBounds(map: MapData | null): Bounds | null {
  if (!map) return null;
  let south = Infinity, west = Infinity, north = -Infinity, east = -Infinity;
  for (const { key } of LAYER_DEFS) {
    for (const f of featuresOf(map.layers?.[key])) {
      walkCoords(f.geometry?.coordinates, (lon, lat) => {
        if (!plausibleLonLat(lon, lat)) return;
        if (lat < south) south = lat;
        if (lat > north) north = lat;
        if (lon < west) west = lon;
        if (lon > east) east = lon;
      });
    }
  }
  if (!Number.isFinite(south) || !Number.isFinite(west)) return null;
  // a single point still needs a visible extent
  const padLat = Math.max((north - south) * 0.1, 0.0005);
  const padLon = Math.max((east - west) * 0.1, 0.0005);
  return {
    south: south - padLat, north: north + padLat,
    west: west - padLon, east: east + padLon,
  };
}

/** Candidate finding ids a feature can claim: explicit finding_id, an
 *  embedded related_findings id list, or the feature's own observation id. */
function candidateIds(feature: GeoJsonFeature): Set<string> {
  const ids = new Set<string>();
  const p = feature.properties ?? {};
  if (typeof p.finding_id === "string") ids.add(p.finding_id);
  if (Array.isArray(p.related_findings)) {
    for (const x of p.related_findings) {
      if (typeof x === "string") ids.add(x);
      else if (x && typeof x.id === "string") ids.add(x.id);
    }
  }
  if (typeof p.id === "string" && p.id) ids.add(p.id);
  return ids;
}

/** Findings from the payload's related_findings list tied to this feature. */
export function findingsForFeature(
  feature: GeoJsonFeature,
  relatedFindings: Finding[] | undefined | null,
): Finding[] {
  const ids = candidateIds(feature);
  const p = feature.properties ?? {};
  return (relatedFindings ?? []).filter((f) => {
    if (!f || typeof f.id !== "string") return false;
    if (ids.has(f.id)) return true;
    if (typeof p.id === "string" && f.subject === p.id) return true;
    if (Array.isArray(f.evidence) && typeof p.id === "string" && f.evidence.includes(p.id)) return true;
    return false;
  });
}

/** True when an observation marker should get the red "has finding" ring. */
export function observationFlagged(
  feature: GeoJsonFeature,
  relatedFindings: Finding[] | undefined | null,
): boolean {
  return findingsForFeature(feature, relatedFindings).length > 0
    || (Array.isArray(feature.properties?.related_findings)
        && feature.properties.related_findings.length > 0);
}

/** Deterministic pastel colour per habitat, keyed on its identifying props. */
const HABITAT_PALETTE = [
  "#7cb342", "#26a69a", "#7986cb", "#8d6e63",
  "#66bb6a", "#29b6f6", "#ab47bc", "#ffa726",
];
export function habitatColor(feature: GeoJsonFeature): string {
  const p = feature.properties ?? {};
  const key = String(p.habitat_id ?? p.id ?? p.habitat ?? p.type ?? p.name ?? "");
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  return HABITAT_PALETTE[h % HABITAT_PALETTE.length];
}

/** Leaflet-style descriptors for the feature inspector. */
export interface SelectedFeature {
  layer: MapLayerKey;
  feature: GeoJsonFeature;
  findings: Finding[];
}

export function displayName(feature: GeoJsonFeature, layer: MapLayerKey): string {
  const p = feature.properties ?? {};
  if (layer === "observations") {
    return p.common_name || p.species || p.taxon || p.id || "Observation";
  }
  return p.habitat_id || p.habitat || p.name || p.id
    || `${layer} feature ${p?._fieldproof?.feature_index ?? ""}`.trim();
}
