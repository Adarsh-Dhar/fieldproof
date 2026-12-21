import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useSelection } from "../api/selection";

export default function Projects() {
  const { projects, project, setProject } = useSelection();
  const [meta, setMeta] = useState<any>(null);
  const [files, setFiles] = useState<any[]>([]);
  const [err, setErr] = useState("");

  useEffect(() => {
    setMeta(null); setFiles([]); setErr("");
    if (project) {
      api.projectMeta(project).then(setMeta)
        .catch((e) => setErr(`Could not load project: ${e.message}`));
      api.projectFiles(project).then(setFiles)
        .catch((e) => setErr(`Could not load files: ${e.message}`));
    }
  }, [project]);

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
          <table>
            <thead><tr><th>Path</th><th>Bytes</th><th>SHA-256</th></tr></thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.path}>
                  <td><code>{f.path}</code></td>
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
