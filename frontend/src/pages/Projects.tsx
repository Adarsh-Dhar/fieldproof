import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type FileInfo, type ProjectIn } from "../api/client";
import { useSelection } from "../api/selection";

const SEASONS = ["spring", "summer", "autumn", "winter"];

export default function Projects() {
  const { projects, project, setProject } = useSelection();
  const [meta, setMeta] = useState<any>(null);
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [deleting, setDeleting] = useState(false);
  const [delMsg, setDelMsg] = useState("");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<ProjectIn | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState("");

  const refreshFiles = () => {
    if (!project) return;
    api.projectFiles(project).then(setFiles)
      .catch((e) => setErr(`Could not load files: ${e.message}`));
  };

  useEffect(() => {
    setMeta(null); setFiles([]); setErr("");
    setSelected(new Set()); setDelMsg("");
    setEditing(false); setForm(null); setSaveMsg("");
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

  function startEdit() {
    if (!meta) return;
    setForm({
      name: meta.name ?? project ?? "",
      lat: meta.lat, lon: meta.lon,
      jurisdiction: meta.jurisdiction ?? "England",
      survey_type: meta.survey_type ?? "NBW",
      timezone: meta.timezone ?? "Europe/London",
      as_of: meta.as_of ?? "",
      required_seasons: meta.required_seasons ?? [],
      data_classification: meta.data_classification ?? "unspecified",
    });
    setEditing(true); setSaveMsg(""); setErr("");
  }

  async function saveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!project || !form) return;
    setSaving(true); setErr(""); setSaveMsg("");
    try {
      const updated = await api.updateProject(project,
        { ...form, required_seasons: form.required_seasons ?? [] });
      setMeta(updated);
      setEditing(false); setForm(null);
      setSaveMsg("Metadata saved.");
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    } finally {
      setSaving(false);
    }
  }

  const setField = (k: keyof ProjectIn, v: any) =>
    setForm((f) => (f ? { ...f, [k]: v } : f));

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
          <h2>{project} — metadata {" "}
            {!editing && (
              <button className="link" onClick={startEdit}>edit</button>
            )}
          </h2>
          {saveMsg && <p className="ok">{saveMsg}</p>}
          {editing && form ? (
            <form onSubmit={saveEdit}>
              <label>Name <input required value={form.name}
                onChange={(e) => setField("name", e.target.value)} /></label>
              <div className="row">
                <label>Latitude <input required type="number" step="any"
                  value={form.lat}
                  onChange={(e) => setField("lat", +e.target.value)} /></label>
                <label>Longitude <input required type="number" step="any"
                  value={form.lon}
                  onChange={(e) => setField("lon", +e.target.value)} /></label>
              </div>
              <div className="row">
                <label>Jurisdiction <input value={form.jurisdiction ?? "England"} disabled /></label>
                <label>Survey type <input value={form.survey_type ?? "NBW"} disabled /></label>
                <label>Timezone <input value={form.timezone ?? "Europe/London"} disabled /></label>
              </div>
              <label>Assessment date (optional) <input type="date" value={form.as_of}
                onChange={(e) => setField("as_of", e.target.value)} /></label>
              <fieldset>
                <legend>Required seasons</legend>
                {SEASONS.map((s) => (
                  <label key={s} className="inline">
                    <input type="checkbox"
                      checked={(form.required_seasons ?? []).includes(s)}
                      onChange={(e) => setField("required_seasons",
                        e.target.checked
                          ? [...(form.required_seasons ?? []), s]
                          : (form.required_seasons ?? []).filter((x) => x !== s))} />
                    {s}
                  </label>
                ))}
              </fieldset>
              <label>Data classification
                <select value={form.data_classification}
                  onChange={(e) => setField("data_classification", e.target.value)}>
                  <option value="synthetic">synthetic</option>
                  <option value="real">real</option>
                  <option value="unspecified">unspecified</option>
                </select>
              </label>
              <button disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>{" "}
              <button type="button" className="link" disabled={saving}
                onClick={() => { setEditing(false); setForm(null); setErr(""); }}>
                Cancel
              </button>
            </form>
          ) : (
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
          )}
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
