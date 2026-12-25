import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import L from "leaflet";
import {
  GeoJSON, LayersControl, MapContainer, TileLayer, useMap,
} from "react-leaflet";
import { api, type Finding, type GeoJsonFeature, type MapData } from "../api/client";
import {
  LAYER_DEFS, displayName, findingsForFeature, habitatColor, layerCounts,
  mapBounds, observationFlagged, type Bounds, type MapLayerKey,
  type SelectedFeature,
} from "../api/mapUtils";
import { useSelection } from "../api/selection";
import StatusBadge from "../components/StatusBadge";

const TILE_URL = (import.meta as any).env?.VITE_MAP_TILE_URL
  ?? "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

/* ---------- Leaflet styles ---------- */

const boundaryStyle: L.PathOptions = {
  color: "#ef6c00", weight: 3, fillColor: "#ef6c00", fillOpacity: 0.04,
};
const gapStyle: L.PathOptions = {
  color: "#c62828", weight: 3, fillColor: "#c62828", fillOpacity: 0.22,
  dashArray: "6 4",
};
const plannedStyle: L.PathOptions = {
  color: "#1565c0", weight: 3, dashArray: "8 6",
};
const trackStyle: L.PathOptions = { color: "#2e7d32", weight: 3 };

function habitatStyle(feature: GeoJsonFeature): L.PathOptions {
  const c = habitatColor(feature);
  return { color: c, weight: 2, fillColor: c, fillOpacity: 0.25 };
}

type ObsShape = "circle" | "diamond" | "square" | "triangle";

/** Map the recorded activity term to a distinct symbol. Terminology follows
 *  the evidence data itself — no biological event is inferred from a
 *  species name. */
function observationShape(activity: unknown): ObsShape {
  const a = String(activity ?? "").trim().toLowerCase();
  if (!a || a === "unknown" || a === "n/a") return "triangle";
  if (a.includes("feed") || a.includes("buzz") || a.includes("forag")) {
    return "diamond";
  }
  if (a.includes("roost") || a.includes("emerg") || a.includes("exit")) {
    return "square";
  }
  return "circle";  // bat pass and any other recorded activity
}

const SHAPE_SVG: Record<ObsShape, string> = {
  circle: '<circle cx="12" cy="12" r="9" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>',
  diamond: '<rect x="4.5" y="4.5" width="15" height="15" rx="2" transform="rotate(45 12 12)" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>',
  square: '<rect x="4.5" y="4.5" width="15" height="15" rx="2" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>',
  triangle: '<polygon points="12,3.5 20.5,20 3.5,20" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>',
};

function observationMarker(
  feature: GeoJsonFeature, latlng: L.LatLng,
  related: Finding[],
): L.Marker {
  const flagged = observationFlagged(feature, related);
  const shape = observationShape(feature.properties?.activity);
  const fill = flagged ? "#ff8a80" : "#7b1fa2";
  const stroke = flagged ? "#c62828" : "#4a148c";
  const w = flagged ? 3 : 2;
  const svg = SHAPE_SVG[shape]
    .split("{fill}").join(fill)
    .split("{stroke}").join(stroke)
    .split("{w}").join(String(w));
  return L.marker(latlng, {
    icon: L.divIcon({
      className: "obs-marker",
      html: `<svg width="24" height="24" viewBox="0 0 24 24" ` +
            `role="img" aria-label="${shape} observation marker">${svg}</svg>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12],
    }),
  });
}

/* ---------- Map helper components ---------- */

function FitBounds({ bounds, fallback }: { bounds: Bounds | null; fallback: [number, number] }) {
  const map = useMap();
  useEffect(() => {
    if (bounds) {
      map.fitBounds(
        L.latLngBounds([bounds.south, bounds.west], [bounds.north, bounds.east]).pad(0.1),
      );
    } else {
      map.setView(fallback, 6);
    }
  }, [map, bounds, fallback]);
  return null;
}

/* ---------- Inspector ---------- */

function PropsTable({ props }: { props: Record<string, any> }) {
  const entries = Object.entries(props)
    .filter(([k]) => !k.startsWith("_"))
    .filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return null;
  return (
    <table className="map-props">
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k}>
            <td className="map-prop-key">{k}</td>
            <td>{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function FindingList({ findings, runId }: {
  findings: Finding[]; runId: string;
}) {
  if (!findings.length) return null;
  return (
    <div className="map-findings">
      <h3>Related findings</h3>
      {findings.map((f) => (
        <div key={f.id} className="map-finding">
          <div className="finding-head">
            <code>{f.id}</code> <StatusBadge value={f.severity} />{" "}
            <span className="rule">{f.rule}</span>
          </div>
          <p className="hint">{f.message}</p>
          {!!f.evidence?.length && (
            <p className="hint">Evidence: {f.evidence.join(", ")}</p>
          )}
          <p>
            <Link to={`/findings?run=${encodeURIComponent(runId)}` +
                      `&finding=${encodeURIComponent(f.id)}`}>
              Open finding
            </Link>
          </p>
        </div>
      ))}
    </div>
  );
}

function Inspector({ sel, map, runId }: {
  sel: SelectedFeature; map: MapData; runId: string;
}) {
  const { feature, layer, findings } = sel;
  const p = feature.properties ?? {};
  const prov = p._fieldproof ?? {};
  const layerLabel = LAYER_DEFS.find((d) => d.key === layer)?.label ?? layer;

  return (
    <div className="map-inspector">
      <h2>{displayName(feature, layer)}</h2>
      <p className="hint">
        {layerLabel} · feature {prov.feature_index ?? "—"}
        {p.kind ? ` · ${p.kind}` : ""}
      </p>

      {layer === "observations" && (
        <dl className="meta">
          <dt>Observation</dt><dd><code>{p.id ?? "—"}</code></dd>
          <dt>Species</dt><dd>{p.species ?? p.taxon ?? "—"}</dd>
          {p.common_name && <><dt>Common name</dt><dd>{p.common_name}</dd></>}
          <dt>Activity</dt><dd>{p.activity ?? "—"}</dd>
          <dt>Survey</dt><dd>{p.survey_id ?? "—"}</dd>
          <dt>Date</dt><dd>{p.date ?? p.datetime ?? "—"}</dd>
          {p.time && <><dt>Time</dt><dd>{p.time}</dd></>}
          <dt>Location</dt><dd>{p.location_name ?? "—"}</dd>
          <dt>Coordinates</dt>
          <dd>{p.lon != null && p.lat != null
            ? `${Number(p.lat).toFixed(5)}, ${Number(p.lon).toFixed(5)}` : "—"}</dd>
          <dt>Uncertainty</dt><dd>{p.uncertainty_m != null ? `${p.uncertainty_m} m` : "—"}</dd>
        </dl>
      )}

      {layer === "coverage_gaps" && (
        <dl className="meta">
          <dt>Finding</dt><dd><code>{p.finding_id ?? "—"}</code></dd>
          <dt>Rule</dt><dd>{p.rule ?? "—"}</dd>
          <dt>Severity</dt><dd>{p.severity ?? "—"}</dd>
          <dt>Status</dt><dd>{p.status ?? "—"}</dd>
          <dt>Subject</dt><dd>{p.subject ?? "—"}</dd>
          {p.message && <><dt>Message</dt><dd>{p.message}</dd></>}
          {!!p.evidence?.length && (
            <><dt>Evidence</dt><dd>{p.evidence.join(", ")}</dd></>)
          }
          {p.kind === "habitat_coverage_review" && (
            <p className="hint">
              This habitat polygon is flagged for coverage review — the recorded
              track was not found within the configured tolerance. It does not
              prove the habitat was unsurveyed.
            </p>
          )}
        </dl>
      )}

      {(layer === "boundary" || layer === "habitats"
        || layer === "planned_route" || layer === "survey_tracks") && (
        <dl className="meta">
          {p.habitat && <><dt>Habitat</dt><dd>{p.habitat}</dd></>}
          {p.survey_id && <><dt>Survey</dt><dd>{p.survey_id}</dd></>}
          {p.segment != null && <><dt>Segment</dt><dd>{String(p.segment)}</dd></>}
        </dl>
      )}

      <h3>Source provenance</h3>
      <dl className="meta">
        <dt>Source file</dt><dd>{prov.source_file || p.source_file || "—"}</dd>
        <dt>Row</dt><dd>{prov.source_row ?? p.source_row ?? "—"}</dd>
        <dt>SHA-256</dt>
        <dd><code className="sha">{prov.file_sha256 || p.file_sha256 || "—"}</code></dd>
      </dl>

      <PropsTable props={p} />
      <FindingList findings={findings} runId={runId} />
      <p>
        <Link to="/findings">Open findings for this run</Link>
      </p>
    </div>
  );
}

/* ---------- Page ---------- */

export default function EvidenceMap() {
  const { project, runId, Selectors } = useSelection();
  const [map, setMap] = useState<MapData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<SelectedFeature | null>(null);
  const [tilesFailed, setTilesFailed] = useState(false);
  const [center, setCenter] = useState<[number, number]>([54.0, -2.0]);

  useEffect(() => {
    if (!project) return;
    api.projectMeta(project)
      .then((m: any) => {
        const lat = Number(m?.lat), lon = Number(m?.lon);
        if (Number.isFinite(lat) && Number.isFinite(lon)) setCenter([lat, lon]);
      })
      .catch(() => { /* fallback centre is fine */ });
  }, [project]);

  useEffect(() => {
    setMap(null); setSelected(null); setError(""); setTilesFailed(false);
    if (!runId) return;
    setLoading(true);
    api.mapData(runId)
      .then(setMap)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [runId]);

  const bounds = useMemo(() => mapBounds(map), [map]);
  const counts = useMemo(() => layerCounts(map), [map]);

  const onEach = (layer: MapLayerKey) => (feature: any, lyr: L.Layer) => {
    lyr.on("click", () => {
      const f = feature as GeoJsonFeature;
      setSelected({
        layer, feature: f,
        findings: findingsForFeature(f, map?.related_findings),
      });
    });
  };

  const related = map?.related_findings ?? [];

  return (
    <section className="map-page">
      <h1>Evidence Map</h1>
      <Selectors />
      {!project && <p>Select a project to view its evidence map.</p>}
      {project && !runId && (
        <p className="card">Run an audit first to create an evidence map.</p>
      )}
      {loading && <p><span className="spinner" />Loading map data…</p>}
      {error && <p className="error">Could not load map data: {error}</p>}

      {runId && map && !loading && (
        <>
          <div className="map-snapshot card">
            <strong>{map.project || project}</strong>
            {" · run "}<code>{map.run_id}</code>
            <span className="hint">
              {" · "}Audit snapshot · CRS {map.crs}
              {map.manifest_sha256
                ? ` · manifest ${String(map.manifest_sha256).slice(0, 12)}…` : ""}
            </span>
            <div className="map-counts">
              <span><strong>{counts.observations}</strong> observations</span>
              <span><strong>{counts.habitats}</strong> habitats</span>
              <span><strong>{counts.coverage_gaps}</strong> coverage reviews</span>
              <span><strong>{counts.boundary}</strong> boundary</span>
            </div>
            {!!map.warnings?.length && (
              <details className="map-warnings">
                <summary className="hint">
                  {map.warnings.length} data warning{map.warnings.length > 1 ? "s" : ""}
                </summary>
                <ul>{map.warnings.map((w, i) => <li key={i} className="hint">{w}</li>)}</ul>
              </details>
            )}
          </div>

          <div className="map-layout">
            {/* Left: legend + unlocated observations */}
            <aside className="map-side">
              <div className="card">
                <h2>Map layers</h2>
                <ul className="map-legend">
                  <li><i className="swatch" style={{ borderColor: "#ef6c00" }} /> Site boundary</li>
                  <li><i className="swatch habitat" /> Habitat polygons</li>
                  <li><i className="swatch" style={{ borderColor: "#1565c0", borderStyle: "dashed" }} /> Planned route</li>
                  <li><i className="swatch" style={{ borderColor: "#2e7d32" }} /> Recorded tracks</li>
                  <li><i className="swatch" style={{ borderColor: "#c62828", background: "#c6282833" }} /> Coverage review</li>
                  <li><i className="swatch" style={{ borderRadius: "50%", background: "#7b1fa2", borderColor: "#4a148c" }} /> Observation</li>
                </ul>
                <p className="hint">Toggle layers with the control on the map.</p>
              </div>

              {!!map.unlocated_observations?.length && (
                <div className="card">
                  <h2>Unlocated observations</h2>
                  <p className="hint">
                    These records have missing or invalid coordinates and are
                    not plotted — no position is invented for them.
                  </p>
                  <ul className="plain">
                    {map.unlocated_observations.map((o) => (
                      <li key={o.id}>
                        <code>{o.id}</code>{" "}
                        <span className="hint">{o.reason}</span>
                        <div className="hint">
                          {o.source_file}
                          {o.source_row != null ? ` · row ${o.source_row}` : ""}
                          {` · lat=${o.lat} lon=${o.lon}`}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </aside>

            {/* Centre: map */}
            <div className="map-center">
              {tilesFailed && (
                <p className="error map-tile-warning">
                  Background map tiles are unavailable — evidence layers are
                  still shown on a plain background.
                </p>
              )}
              <MapContainer
                key={runId}
                center={center}
                zoom={bounds ? 10 : 6}
                scrollWheelZoom
                className="evidence-map"
              >
                <TileLayer
                  attribution={TILE_ATTRIBUTION}
                  url={TILE_URL}
                  eventHandlers={{ tileerror: () => setTilesFailed(true) }}
                />
                <FitBounds bounds={bounds} fallback={center} />
                <LayersControl position="topright">
                  <LayersControl.Overlay name="Site boundary" checked>
                    <GeoJSON
                      data={map.layers.boundary as any}
                      style={() => boundaryStyle}
                      onEachFeature={onEach("boundary")}
                    />
                  </LayersControl.Overlay>
                  <LayersControl.Overlay name="Habitat polygons" checked>
                    <GeoJSON
                      data={map.layers.habitats as any}
                      style={(f: any) => habitatStyle(f as GeoJsonFeature)}
                      onEachFeature={onEach("habitats")}
                    />
                  </LayersControl.Overlay>
                  <LayersControl.Overlay name="Planned survey route" checked>
                    <GeoJSON
                      data={map.layers.planned_route as any}
                      style={() => plannedStyle}
                      onEachFeature={onEach("planned_route")}
                    />
                  </LayersControl.Overlay>
                  <LayersControl.Overlay name="Recorded survey tracks" checked>
                    <GeoJSON
                      data={map.layers.survey_tracks as any}
                      style={() => trackStyle}
                      onEachFeature={onEach("survey_tracks")}
                    />
                  </LayersControl.Overlay>
                  <LayersControl.Overlay name="Coverage review areas" checked>
                    <GeoJSON
                      data={map.layers.coverage_gaps as any}
                      style={(f: any) =>
                        (f?.properties?.kind === "habitat_coverage_review"
                          ? { ...gapStyle, dashArray: undefined, fillOpacity: 0.12 }
                          : gapStyle)}
                      onEachFeature={onEach("coverage_gaps")}
                    />
                  </LayersControl.Overlay>
                  <LayersControl.Overlay name="Species observations" checked>
                    <GeoJSON
                      data={map.layers.observations as any}
                      pointToLayer={(f: any, ll: L.LatLng) =>
                        observationMarker(f as GeoJsonFeature, ll, related)}
                      onEachFeature={onEach("observations")}
                    />
                  </LayersControl.Overlay>
                </LayersControl>
              </MapContainer>
            </div>

            {/* Right: inspector */}
            <aside className="map-side map-inspector-side">
              {selected ? (
                <Inspector sel={selected} map={map} runId={runId} />
              ) : (
                <div className="card">
                  <h2>Selected feature</h2>
                  <p className="hint">
                    Click any map feature — an observation, habitat, route
                    segment, track or coverage review — to inspect its original
                    evidence and related findings.
                  </p>
                </div>
              )}
            </aside>
          </div>
        </>
      )}
    </section>
  );
}
