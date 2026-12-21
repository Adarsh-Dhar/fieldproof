import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type FileInfo } from "../api/client";
import { useSelection } from "../api/selection";

export default function Projects() {
  const { projects, project, setProject } = useSelection();
  const [meta, setMeta] = useState<any>(null);
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [deleting, setDeleting] = useState(false);
  const [delMsg, setDelMsg] = useState("");

  const refreshFiles = () => {
    if (!project) return;
    api.projectFiles(project).then(setFiles)
      .catch((e) => setErr(`Could not load files: ${e.message}`));
  };

  useEffect(() => {
    setMeta(null); setFiles([]); setErr("");
    setSelected(new Set()); setDelMsg("");
    if (project) {
      api.projectMeta(project).then(setMeta)
        .catch((e) => setErr(`Could not load project: ${e.message}`));
      refreshFiles();
    }
  }, [project]); // eslint-disable-line

  const deletable = files.filter((f) => f.path !== "project.json");
  const allSelected = deletable.length > 0 && selected.size === deletable.length;

  function toggle(path: string) {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(path)) next.delete(path); else next.add(path);
      return next;
    });
  }

  function toggleAll() {
    setSelected(allSelected ? new Set()
      : new Set(deletable.map((f) => f.path)));
  }

  async function removeSelected() {
    if (!project || selected.size === 0) return;
    const paths = [...selected];
    if (!window.confirm(
      `Delete ${paths.length} file${paths.length === 1 ? "" : "s"} from ` +
      `project "${project}"? This cannot be undone.`)) return;
    setDeleting(true); setDelMsg(""); setErr("");
    const failed: { path: string; message: string }[] = [];
    let removed = 0;
    for (const path of paths) {
      try {
        await api.deleteFile(project, path);
        removed++;
      } catch (e: any) {
        failed.push({ path, message: String(e?.message ?? e) });
      }
    }
    setDeleting(false);
    setSelected(new Set(failed.map((f) => f.path)));
    setDelMsg(`Deleted ${removed} file${removed === 1 ? "" : "s"}.` +
      (failed.length ? ` ${failed.length} could not be deleted.` : ""));
    if (failed.length) setErr(failed.map((f) => `${f.path}: ${f.message}`).join("\n"));
    refreshFiles();
  }

  return (
    <section>
      <h1>Projects</h1>
      <div className="card">
        <h2>Project folders <Link className="link" to="/new">+ new</Link></h2>
        <ul className="plain">
          {projects.map((p) => (
            <li key={p}>
              <button className="link" onClick={() => setProject(p)}>{p}</button>
              {p === project && " ← selected"}
            </li>
          ))}
          {!projects.length && <li>No projects yet.</li>}
        </ul>
      </div>
      {err && <p className="error">{err}</p>}
      {meta && (
        <div className="card">
          <h2>{project} — metadata</h2>
          <dl className="meta">
            <dt>Name</dt><dd>{meta.name}</dd>
            <dt>Location</dt><dd>{meta.lat}, {meta.lon}</dd>
            <dt>Jurisdiction</dt><dd>{meta.jurisdiction}</dd>
            <dt>Survey type</dt><dd>{meta.survey_type}</dd>
            <dt>Timezone</dt><dd>{meta.timezone}</dd>
            <dt>As of</dt><dd>{meta.as_of || "—"}</dd>
            <dt>Required seasons</dt><dd>{(meta.required_seasons ?? []).join(", ") || "—"}</dd>
            <dt>Data classification</dt><dd>{meta.data_classification ?? "—"}</dd>
          </dl>
          <h3>Files ({files.length})</h3>
          {files.length > 0 && deletable.length > 0 && (
            <p>
              <label className="inline">
                <input type="checkbox" checked={allSelected}
                  onChange={toggleAll} disabled={deleting} />
                Select all ({deletable.length})
              </label>{" "}
              <button onClick={removeSelected}
                disabled={deleting || selected.size === 0}>
                {deleting ? "Deleting…" : `Delete selected (${selected.size})`}
              </button>{" "}
              {selected.size > 0 && !deleting && (
                <button className="link" onClick={() => setSelected(new Set())}>
                  Clear selection
                </button>
              )}
            </p>
          )}
          {delMsg && <p className="ok">{delMsg}</p>}
          <table>
            <thead>
              <tr>
                <th style={{ width: "2em" }}></th>
                <th>Path</th><th>Bytes</th><th>SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.path}>
                  <td>
                    <input type="checkbox" checked={selected.has(f.path)}
                      onChange={() => toggle(f.path)}
                      disabled={deleting || f.path === "project.json"}
                      aria-label={`Select ${f.path}`} />
                  </td>
                  <td><code>{f.path}</code>{f.path === "project.json" && " (protected)"}</td>
                  <td>{f.bytes}</td>
                  <td><code>{f.sha256.slice(0, 16)}…</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
