import { useEffect, useRef, useState } from "react";
import { api, type FileInfo } from "../api/client";
import { useSelection } from "../api/selection";

export default function EvidenceUpload() {
  const { project, Selectors } = useSelection();
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [log, setLog] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const dirInput = useRef<HTMLInputElement>(null);

  const refresh = () => {
    if (!project) return;
    api.projectFiles(project).then(setFiles)
      .catch((e) => setErr(`Could not load project files: ${e.message}`));
  };
  useEffect(() => { setFiles([]); setErr(""); refresh(); }, [project]); // eslint-disable-line

  async function upload(list: FileList | null) {
    if (!list || !project) return;
    setBusy(true); setErr("");
    for (const file of Array.from(list)) {
      // preserve relative path (e.g. photos/x.jpg) where the browser exposes it
      const rel = (file as any).webkitRelativePath || file.name;
      try {
        const r: any = await api.uploadFile(project, file, rel);
        setLog((l) => [...l, `stored ${r.stored} (${r.bytes} bytes)`]);
      } catch (e: any) {
        setLog((l) => [...l, `FAILED ${rel}: ${e.message}`]);
      }
    }
    setBusy(false);
    refresh();
    if (input.current) input.current.value = "";
    if (dirInput.current) dirInput.current.value = "";
  }

  return (
    <section>
      <h1>Evidence upload</h1>
      <Selectors />
      {!project && <p>Select a project first.</p>}
      {project && (
        <div className="card">
          <p>Upload the report (PDF/DOCX/MD/TXT), observations.csv, surveys.csv,
            GeoJSON files and photos. Existing files are never overwritten.</p>
          <input ref={input} type="file" multiple disabled={busy}
            onChange={(e) => upload(e.target.files)} />{" "}
          <input ref={dirInput} type="file" multiple disabled={busy}
            {...({ webkitdirectory: "", directory: "" } as any)}
            onChange={(e) => upload(e.target.files)} />
          <p className="hint">The second picker accepts a whole folder
            (e.g. <code>photos/</code>) and keeps relative paths.</p>
          {err && <p className="error">{err}</p>}
          {busy && <p>Uploading…</p>}
          {log.length > 0 && (
            <pre className="log">{log.join("\n")}</pre>
          )}
          <h3>Project files ({files.length})</h3>
          <table>
            <thead><tr><th>Path</th><th>Bytes</th><th>Type</th><th>SHA-256</th></tr></thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.path}>
                  <td><code>{f.path}</code></td>
                  <td>{f.bytes}</td>
                  <td>{f.type}</td>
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
