import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type ProjectReadiness, type ReadinessCheck,
         type ReadinessStatus } from "../api/client";
import { useSelection } from "../api/selection";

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
