import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import L from "leaflet";
import EvidenceMap from "./EvidenceMap";
import { api, type GeoJsonFeature, type MapData } from "../api/client";

// react-leaflet needs a real DOM map; capture GeoJSON props instead so the
// test can invoke pointToLayer/onEachFeature directly.
const geoJson = vi.hoisted(() => ({ calls: [] as any[] }));
vi.mock("react-leaflet", () => {
  const LayersControl: any = ({ children }: any) => <div>{children}</div>;
  LayersControl.Overlay = ({ children }: any) => <div>{children}</div>;
  return {
    MapContainer: ({ children }: any) =>
      <div data-testid="map">{children}</div>,
    TileLayer: () => null,
    useMap: () => ({ fitBounds: () => {}, setView: () => {} }),
    LayersControl,
    GeoJSON: (props: any) => {
      geoJson.calls.push(props);
      return null;
    },
  };
});

vi.mock("../api/client", async (importOriginal) => {
  const orig = await importOriginal<typeof import("../api/client")>();
  return {
    ...orig,
    api: {
      ...orig.api,
      mapData: vi.fn(),
      projectMeta: vi.fn().mockResolvedValue({ lat: 54.0, lon: -2.0 }),
    },
  };
});

vi.mock("../api/selection", () => ({
  useSelection: () => ({
    project: "p1",
    runId: "run-api-1",
    runs: [],
    Selectors: () => null,
  }),
}));

function feature(id: string, activity: string, extra: any = {}): GeoJsonFeature {
  return {
    type: "Feature",
    geometry: { type: "Point", coordinates: [-2.0, 54.0] },
    properties: { id, activity, species: "Pipistrellus pipistrellus", ...extra },
  };
}

const finding: any = {
  id: "F-1", severity: "high", rule: "coverage.gap",
  message: "Observation lacks survey coverage.", evidence: ["OBS-5"],
  subject: "", node: "coverage",
};

const mapData: MapData = {
  run_id: "run-api-1",
  project: "p1",
  crs: "EPSG:4326",
  manifest_sha256: "abc",
  layers: {
    boundary: { type: "FeatureCollection", features: [] },
    habitats: { type: "FeatureCollection", features: [] },
    planned_route: { type: "FeatureCollection", features: [] },
    survey_tracks: { type: "FeatureCollection", features: [] },
    coverage_gaps: { type: "FeatureCollection", features: [] },
    observations: {
      type: "FeatureCollection",
      features: [
        feature("OBS-1", "bat pass"),
        feature("OBS-2", "feeding buzz"),
        feature("OBS-3", "roost emergence"),
        feature("OBS-4", ""),
        feature("OBS-5", "bat pass"),
      ],
    },
  },
  unlocated_observations: [],
  related_findings: [finding],
  warnings: [],
};

function observationGeoJson() {
  return geoJson.calls.find((c) => typeof c.pointToLayer === "function");
}

function markerHtml(f: GeoJsonFeature): string {
  const marker = observationGeoJson().pointToLayer(
    f, L.latLng(54, -2)) as L.Marker;
  return (marker.options.icon as L.DivIcon).options.html as string;
}

describe("EvidenceMap", () => {
  beforeEach(() => {
    geoJson.calls.length = 0;
    vi.mocked(api.mapData).mockResolvedValue(mapData);
  });

  it("selects a distinct symbol per activity type", async () => {
    render(<MemoryRouter><EvidenceMap /></MemoryRouter>);
    await waitFor(() => expect(observationGeoJson()).toBeTruthy());
    const obs = mapData.layers.observations.features;
    expect(markerHtml(obs[0])).toContain("<circle");
    expect(markerHtml(obs[1])).toContain("rotate(45");
    expect(markerHtml(obs[2])).toContain("<rect");
    expect(markerHtml(obs[2])).not.toContain("rotate(45");
    expect(markerHtml(obs[3])).toContain("<polygon");
  });

  it("marks flagged observations with the red outline", async () => {
    render(<MemoryRouter><EvidenceMap /></MemoryRouter>);
    await waitFor(() => expect(observationGeoJson()).toBeTruthy());
    const obs = mapData.layers.observations.features;
    // OBS-5 matches the related finding through its evidence list.
    expect(markerHtml(obs[4])).toContain("#c62828");
    expect(markerHtml(obs[0])).not.toContain("#c62828");
  });

  it("links inspector findings to the findings page deep link", async () => {
    render(<MemoryRouter><EvidenceMap /></MemoryRouter>);
    await waitFor(() => expect(observationGeoJson()).toBeTruthy());
    const obs = mapData.layers.observations.features[4];
    const geo = observationGeoJson();
    let clickCb: (() => void) | undefined;
    const fakeLayer = { on: (ev: string, cb: () => void) => {
      if (ev === "click") clickCb = cb;
    } };
    act(() => geo.onEachFeature(obs, fakeLayer));
    act(() => clickCb!());
    const link = await screen.findByRole("link", { name: "Open finding" });
    expect(link).toHaveAttribute(
      "href", "/findings?run=run-api-1&finding=F-1");
    expect(screen.getAllByText("OBS-5").length).toBeGreaterThan(0);
  });
});
