import { useEffect, useRef, useState } from "react";
import {
  api, ApiError, notifyEvidenceChanged, type FileInfo,
} from "../api/client";
import { useSelection } from "../api/selection";
import {
  planSelection, MIN_UPLOAD_GAP_MS,
  type PickedFile, type SelectionPlan, type UploadMode,
} from "../api/uploadPlan";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import { useAuth } from "../context/AuthContext";

interface FailedUpload { path: string; message: string }
interface Progress {
  done: number; total: number; current: string;
  stored: number; skipped: number;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function pickedFrom(list: FileList | null, mode: UploadMode): PickedFile[] {
  if (!list) return [];
  return Array.from(list).map((file) => ({
    name: file.name,
    relPath: (file as any).webkitRelativePath || file.name,
    size: file.size,
    file,
  }));
}

export default function EvidenceUpload() {
  const { project, Selectors } = useSelection();
  const { can } = useAuth();
  const canManage = can("projects.manage");
  const [requiredFiles, setRequiredFiles] =
    useState<string[]>(["observations.csv", "surveys.csv"]);
  useEffect(() => {
    let stale = false;
    setRequiredFiles(["observations.csv", "surveys.csv"]);
    if (!project) return;
    (async () => {
      const meta: any = await api.projectMeta(project);
      if (!meta?.survey_module_id) return;   // legacy NBW project
      const found = (await api.surveyModules())
        .find((m) => m.id === meta.survey_module_id);
      if (found && !stale) setRequiredFiles(found.required_files);
    })().catch(() => { /* keep the NBW wording */ });
    return () => { stale = true; };
  }, [project]);
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [err, setErr] = useState("");
  const [plan, setPlan] = useState<SelectionPlan | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [failed, setFailed] = useState<FailedUpload[]>([]);
  const [paused, setPaused] = useState("");
  const [done, setDone] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [deleting, setDeleting] = useState(false);
  const [delMsg, setDelMsg] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const dirInput = useRef<HTMLInputElement>(null);
  // Mutable upload state shared across renders.
  const queue = useRef<PickedFile[]>([]);
  const index = useRef(0);
  const cancelled = useRef(false);
  const running = useRef(false);
  const failsRef = useRef<FailedUpload[]>([]);
  const storedRef = useRef(0);

  const refresh = () => {
    if (!project) return;
    api.projectFiles(project).then(setFiles)
      .catch((e) => setErr(`Could not load project files: ${e.message}`));
  };
  useEffect(() => {
    setFiles([]); setErr(""); setPlan(null); setFailed([]);
    setProgress(null); setDone(false); setSelected(new Set());
    setDelMsg("");
    if (project) {
      api.projectFiles(project).then(setFiles).catch((e) =>
        setErr(`Could not load project files: ${e.message}`));
    }
  }, [project]);

  // File listing is visible to evidence.read holders; upload and delete
  // controls require projects.manage (enforced by the backend too).
  const deletable = canManage
    ? files.filter((f) => f.path !== "project.json") : [];
  const allSelected = deletable.length > 0 && selected.size === deletable.length;

  function toggleFile(path: string) {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(path)) next.delete(path); else next.add(path);
      return next;
    });
  }

  function toggleAllFiles() {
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
    const failedDel: string[] = [];
    let removed = 0;
    for (const path of paths) {
      try {
        await api.deleteFile(project, path);
        removed++;
      } catch {
        failedDel.push(path);
      }
    }
    setDeleting(false);
    setSelected(new Set(failedDel));
    setDelMsg(`Deleted ${removed} file${removed === 1 ? "" : "s"}.` +
      (failedDel.length ? ` ${failedDel.length} could not be deleted.` : ""));
    refresh();
    if (project) notifyEvidenceChanged(project);
  }

  function inspect(list: FileList | null, mode: UploadMode) {
    setErr(""); setDone(false); setFailed([]); setPaused("");
    setProgress(null);
    const picked = pickedFrom(list, mode);
    if (picked.length === 0) return;
    setPlan(planSelection(picked, mode));
  }

  function resetPickers() {
    if (fileInput.current) fileInput.current.value = "";
    if (dirInput.current) dirInput.current.value = "";
  }

  async function runQueue() {
    if (!project || running.current) return;
    running.current = true;
    cancelled.current = false;
    const total = queue.current.length;
    let stored = storedRef.current;
    const fails = failsRef.current;
    setFailed(fails); setDone(false); setPaused("");

    while (index.current < queue.current.length) {
      if (cancelled.current) break;
      const item = queue.current[index.current];
      const rel = item.relPath || item.name;
      setProgress({ done: index.current, total, current: rel,
                    stored, skipped: 0 });
      try {
        if (!project) throw new ApiError(0, "NO_PROJECT", "No project selected.");
        const r: any = await api.uploadFile(project, item.file!, rel,
                                          plan?.mode ?? "evidence");
        stored++;
        storedRef.current = stored;
        setProgress({ done: index.current + 1, total, current: rel,
                      stored, skipped: 0 });
      } catch (e: any) {
        const message = e instanceof ApiError ? e.message : String(e?.message ?? e);
        if (e instanceof ApiError && (e.status === 429 || e.network)) {
          // Pause the batch — do not hammer a rate-limited or unreachable
          // server. Remaining files stay queued for an explicit resume.
          setPaused(
            e.status === 429
              ? `Upload paused: ${message}` +
                (e.retryAfterSeconds ? ` Try again in ~${e.retryAfterSeconds}s.` : "")
              : `Upload paused: ${message}`,
          );
          setProgress({ done: index.current, total, current: rel,
                        stored, skipped: fails.length });
          running.current = false;
          if (project) notifyEvidenceChanged(project);
          return;
        }
        fails.push({ path: rel, message });
        setFailed([...fails]);
      }
      index.current++;
      if (index.current < queue.current.length && !cancelled.current) {
        await sleep(MIN_UPLOAD_GAP_MS);
      }
    }
    storedRef.current = stored;
    if (cancelled.current) {
      setPaused("Upload cancelled. Completed files were kept; " +
                "remaining files were not sent.");
      setProgress({ done: index.current, total, current: "", stored,
                    skipped: fails.length });
      running.current = false;
      if (project) notifyEvidenceChanged(project);
      return;
    }
    setProgress({ done: index.current, total, current: "", stored,
                  skipped: fails.length });
    setDone(true);
    running.current = false;
    refresh();
    resetPickers();
    if (project) notifyEvidenceChanged(project);
  }

  function confirmUpload() {
    if (!plan || plan.fatal.length > 0) return;
    queue.current = plan.accepted;
    index.current = 0;
    failsRef.current = [];
    storedRef.current = 0;
    runQueue();
  }

  function retryFailed() {
    // Re-queue only the files that failed — never the whole batch.
    const byPath = new Map(queue.current.map((q) => [q.relPath || q.name, q]));
    const retry = failed
      .map((f) => byPath.get(f.path))
      .filter((q): q is PickedFile => !!q);
    if (retry.length === 0) return;
    queue.current = retry;
    index.current = 0;
    failsRef.current = [];
    storedRef.current = 0;
    setFailed([]);
    runQueue();
  }

  function cancel() {
    cancelled.current = true;
    running.current = false;
    setPaused("Upload cancelled. Completed files were kept; " +
              "remaining files were not sent.");
  }

  const uploading = progress !== null && !done && !paused;
  const remaining = plan ? plan.accepted.length - (progress?.done ?? 0) : 0;

  return (
    <section>
      <PageHeader title="Evidence upload" />
      <Selectors />
      {!project && <p>Select a project first.</p>}
      {project && (
        <Card title="Upload evidence">
          <p>Upload the report (PDF/DOCX/MD/TXT), {requiredFiles.join(", ")},
            GeoJSON files and photos. Existing files are never overwritten.</p>

          {!canManage && (
            <p className="hint">Your role can view project files but cannot
              upload or delete evidence — sign in as a project manager or
              administrator.</p>
          )}
          {canManage && (<>
          <p>
            <strong>Upload survey documents and data</strong>{" "}
            <span className="hint">(PDF, DOCX, CSV, GeoJSON, JSON, MD, TXT,
              photographs)</span>
            <br />
            <input ref={fileInput} type="file" multiple disabled={uploading}
              accept=".pdf,.docx,.csv,.geojson,.json,.md,.txt,.jpg,.jpeg,.png,.heic,.tif,.tiff"
              onChange={(e) => { inspect(e.target.files, "evidence");
                                 e.target.value = ""; }} />
          </p>
          <p>
            <strong>Upload survey photographs</strong>{" "}
            <span className="hint">(whole photos folder; images only)</span>
            <br />
            <input ref={dirInput} type="file" multiple disabled={uploading}
              accept=".jpg,.jpeg,.png,.heic,.tif,.tiff"
              {...({ webkitdirectory: "", directory: "" } as any)}
              onChange={(e) => { inspect(e.target.files, "photos");
                                 e.target.value = ""; }} />
          </p>
          </>)}

          {err && <p className="error">{err}</p>}

          {plan && !progress && (
            <Card data-testid="selection-summary"
              title={plan.fatal.length > 0
                ? "Wrong folder selected"
                : "Review selection before uploading"}>
              <p>
                {plan.accepted.length} file{plan.accepted.length === 1 ? "" : "s"}{" "}
                ready · {plan.rejected.length} skipped ·{" "}
                {(plan.totalBytes / 1024 / 1024).toFixed(1)} MB
              </p>
              {plan.fatal.map((f) => <p key={f} className="error">{f}</p>)}
              {plan.warnings.map((w) => <p key={w} className="error">{w}</p>)}
              {plan.fatal.length === 0 && (
                <>
                  <p className="hint">
                    No files have been uploaded yet. Confirm to upload{" "}
                    {plan.accepted.length} file{plan.accepted.length === 1 ? "" : "s"}
                    {" "}in batches of up to 100.
                  </p>
                  <button onClick={confirmUpload} disabled={plan.accepted.length === 0}>
                    Upload {plan.accepted.length} file{plan.accepted.length === 1 ? "" : "s"}
                  </button>{" "}
                  <button className="link" onClick={() => setPlan(null)}>
                    Cancel
                  </button>
                </>
              )}
              {plan.rejected.length > 0 && (
                <details>
                  <summary>Skipped files ({plan.rejected.length})</summary>
                  <ul>
                    {plan.rejected.slice(0, 200).map((r) => (
                      <li key={r.path}><code>{r.path}</code> — {r.reason}</li>
                    ))}
                    {plan.rejected.length > 200 && (
                      <li>…and {plan.rejected.length - 200} more</li>
                    )}
                  </ul>
                </details>
              )}
            </Card>
          )}

          {progress && (
            <Card data-testid="upload-progress"
              title={done ? "Upload complete"
                : paused ? "Upload paused" : "Uploading…"}>
              <div className="progress-track">
                <div className="progress-fill"
                  style={{ width: `${progress.total ? (progress.done / progress.total) * 100 : 0}%` }} />
              </div>
              <p>
                {progress.done} / {progress.total} processed ·{" "}
                {progress.stored} stored · {progress.skipped} failed
                {progress.current && !done ? ` · now: ${progress.current}` : ""}
              </p>
              {!done && !paused && (
                <button onClick={cancel}>Cancel upload</button>
              )}
              {paused && (
                <>
                  <p className="error">{paused}</p>
                  <button onClick={runQueue} disabled={remaining <= 0}>
                    Resume ({remaining} remaining)
                  </button>{" "}
                  <button className="link" onClick={() => {
                    cancelled.current = true; setPaused(""); setPlan(null);
                    setProgress(null);
                  }}>Discard remaining</button>
                </>
              )}
            </Card>
          )}

          {done && failed.length > 0 && (
            <Card title="Upload summary">
              <p>
                Stored: <strong>{progress?.stored ?? 0}</strong> ·
                Failed: <strong>{failed.length}</strong>
              </p>
              <details>
                <summary>Failed files ({failed.length})</summary>
                <ul>
                  {failed.map((f) => (
                    <li key={f.path}><code>{f.path}</code> — {f.message}</li>
                  ))}
                </ul>
              </details>
              <button onClick={retryFailed}>Retry failed files only</button>
            </Card>
          )}
          {done && failed.length === 0 && progress && (
            <p className="ok">All {progress.stored} file{progress.stored === 1 ? "" : "s"} stored.</p>
          )}

          <h3>Project files ({files.length})</h3>
          {deletable.length > 0 && (
            <p>
              <label className="inline">
                <input type="checkbox" checked={allSelected}
                  onChange={toggleAllFiles} disabled={deleting} />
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
            <thead><tr><th style={{ width: "2em" }}></th><th>Path</th><th>Bytes</th><th>Type</th><th>SHA-256</th></tr></thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.path}>
                  <td>
                    <input type="checkbox" checked={selected.has(f.path)}
                      onChange={() => toggleFile(f.path)}
                      disabled={deleting || !canManage ||
                                f.path === "project.json"}
                      aria-label={`Select ${f.path}`} />
                  </td>
                  <td><code>{f.path}</code>{f.path === "project.json" && " (protected)"}</td>
                  <td>{f.bytes}</td>
                  <td>{f.type}</td>
                  <td><code>{f.sha256.slice(0, 16)}…</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </section>
  );
}
