import { useCallback, useEffect, useState } from "react";
import {
  CircleMarker, GeoJSON, MapContainer, TileLayer,
} from "react-leaflet";
import { api, ApiError, type ProjectReadiness, type ReadinessCheck,
         type ReadinessStatus } from "../api/client";
import { useSelection } from "../api/selection";

const TILE_URL = (import.meta as any).env?.VITE_MAP_TILE_URL
  ?? "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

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

function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

const CHECK_ICON = { passed: "✓", warning: "!", blocker: "✕" } as const;

function CheckRow({ c }: { c: ReadinessCheck }) {
  return (
    <li className={`check-row rd-${c.status}`}>
      <span className="check-icon" aria-hidden>{CHECK_ICON[c.status]}</span>
      <div className="check-body">
        <div className="check-title">
          <strong>{c.title}</strong>
          {c.file && <code className="check-file">{c.file}</code>}
          {c.locator && c.locator !== "per-row" &&
            <span className="hint">{c.locator}</span>}
        </div>
        <div className="check-message">{c.message}</div>
        {c.action && <div className="check-action">→ {c.action}</div>}
      </div>
    </li>
  );
}

function SpatialPreviewCard({ preview }: {
  preview: NonNullable<ProjectReadiness["spatial_preview"]>;
}) {
  const points = preview.points ?? [];
  const bad = preview.unplottable ?? [];
  const hasBoundary = !!preview.boundary;
  return (
    <div className="card">
      <h2>Coordinate preview</h2>
      <p className="hint">
        {preview.point_count} observation(s) can be plotted
        {hasBoundary ? ` within ${preview.boundary_file}` : ""}.
        This is a pre-audit check — points that cannot be placed are
        listed below, never silently dropped.
      </p>
      {points.length > 0 && (
        <MapContainer
          center={[
            (Math.min(...points.map((p) => p.lat)) +
             Math.max(...points.map((p) => p.lat))) / 2,
            (Math.min(...points.map((p) => p.lon)) +
             Math.max(...points.map((p) => p.lon))) / 2,
          ]}
          zoom={12}
          style={{ height: 280, borderRadius: 6 }}
        >
          <TileLayer attribution={TILE_ATTRIBUTION} url={TILE_URL} />
          {hasBoundary && (
            <GeoJSON data={preview.boundary}
                     style={() => ({ color: "#ef6c00", weight: 2,
                                      fillOpacity: 0.05 })} />
          )}
          {points.map((p) => (
            <CircleMarker key={p.id}
                          center={[p.lat, p.lon]}
                          radius={6}
                          pathOptions={{
                            color: "#4a148c", weight: 2,
                            fillColor: "#7b1fa2", fillOpacity: 0.8,
                          }}>
              <title>{`${p.id}${p.species ? ` — ${p.species}` : ""}`}</title>
            </CircleMarker>
          ))}
        </MapContainer>
      )}
      {bad.length > 0 && (
        <>
          <h3>Unplottable observations</h3>
          <ul className="plain">
            {bad.map((u) => (
              <li key={`${u.row}-${u.id}`}>
                <code>{u.id || `row ${u.row}`}</code>{" "}
                <span className="hint">row {u.row} · lat={u.lat || "—"} ·
                  lon={u.lon || "—"} — {u.message}</span>
                {u.correction &&
                  <div className="hint">→ {u.correction}</div>}
              </li>
            ))}
          </ul>
        </>
      )}
      {points.length === 0 && bad.length === 0 && (
        <p className="hint">No observation coordinates were supplied.</p>)}
    </div>
  );
}

export default function EvidenceReadiness() {
  const { projects, project, setProject } = useSelection();
  const [data, setData] = useState<ProjectReadiness | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    if (!project) { setData(null); return; }
    setLoading(true); setErr("");
    try {
      setData(await api.readiness(project));
    } catch (e) {
      setData(null);
      setErr(e instanceof ApiError ? e.message
              : String((e as any)?.message ?? e));
    } finally {
      setLoading(false);
    }
  }, [project]);

  useEffect(() => { setData(null); load(); }, [load]);

  const groups = data ? groupChecksByCategory(data.checks) : [];
  const fixes = data ? corrections(data.checks) : [];

  return (
    <section>
      <h1>Evidence readiness</h1>
      <div className="selectors">
        <label>Project
          <select value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">— choose —</option>
            {projects.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <label className="inline" style={{ alignSelf: "end" }}>
          <button type="button" onClick={load}
                  disabled={!project || loading}>
            {loading ? "Checking…" : "Recheck evidence"}
          </button>
        </label>
      </div>

      {!project && (
        <div className="card"><p className="hint">
          Choose a project to inspect its evidence before starting an audit.
        </p></div>
      )}
      {loading && !data && <p className="hint"><span className="spinner" />
        Checking evidence…</p>}
      {err && <p className="error">{err}</p>}

      {data && (
        <>
          <div className={`card rd-banner rd-banner-${data.status}`}>
            <div className="rd-status-line">
              <span className="rd-status">{STATUS_LABEL[data.status]}</span>
              <span className="hint">
                Project: {data.project} · checked{" "}
                {new Date(data.checked_at).toLocaleString()} · manifest{" "}
                <code>{data.manifest_sha256.slice(0, 12)}…</code>
              </span>
            </div>
            <div className="rd-counts">
              <div className="rd-count rd-passed">
                <strong>{data.summary.passed}</strong><span>Passed</span></div>
              <div className="rd-count rd-warning">
                <strong>{data.summary.warnings}</strong><span>Warnings</span></div>
              <div className="rd-count rd-blocker">
                <strong>{data.summary.blockers}</strong><span>Blockers</span></div>
            </div>
            {data.status === "blocked" && (
              <p className="error">Technical blockers must be fixed before
                an audit can start.</p>)}
            {data.status === "ready_with_warnings" && (
              <p className="hint">The evidence is usable, but the flagged
                items should be reviewed — the audit may legitimately report
                them as findings.</p>)}
          </div>

          {groups.map(([category, checks]) => (
            <div className="card" key={category}>
              <h2>{category}</h2>
              <ul className="check-list plain">
                {checks.map((c) => <CheckRow key={c.id} c={c} />)}
              </ul>
            </div>
          ))}

          {data.spatial_preview && (
            <SpatialPreviewCard preview={data.spatial_preview} />
          )}

          {!!data.diagnostics?.length && (
            <div className="card">
              <h2>Data diagnostics</h2>
              <ul className="plain">
                {data.diagnostics.map((dg, i) => (
                  <li key={i}>
                    {dg.file && <code>{dg.file}</code>}
                    {dg.row != null && <> row {dg.row}</>}
                    {dg.field && <> · <code>{dg.field}</code></>}
                    {" — "}{dg.message}
                    {dg.correction &&
                      <div className="hint">→ {dg.correction}</div>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="card">
            <h2>File inventory</h2>
            {data.files.length === 0 ? (
              <p className="hint">No files have been uploaded to this
                project yet.</p>
            ) : (
              <table>
                <thead><tr>
                  <th>File</th><th>Size</th><th>SHA-256</th><th>Type</th>
                </tr></thead>
                <tbody>
                  {data.files.map((f) => (
                    <tr key={f.path}>
                      <td><code>{f.path}</code></td>
                      <td>{fmtBytes(f.bytes)}</td>
                      <td><code>{f.sha256.slice(0, 12)}…</code></td>
                      <td>{f.type}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {fixes.length > 0 && (
            <div className="card">
              <h2>Recommended corrections</h2>
              <ul className="check-list plain">
                {fixes.map((c) => <CheckRow key={c.id} c={c} />)}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
