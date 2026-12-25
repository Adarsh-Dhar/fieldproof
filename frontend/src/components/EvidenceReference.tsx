import { useEffect, useState } from "react";
import { api } from "../api/client";

function sourcePath(doc: any): string {
  return String(doc?.source_file ?? doc?.file ?? "").trim();
}

/** Download a snapshot source file through the authenticated client and
 *  open it in a new tab (the bearer token is not sent by plain <a> links). */
async function openSource(runId: string, path: string) {
  const blob = await api.sourceFileBlob(runId, path);
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Shows an evidence ID and lazily fetches the underlying record on expand.
 *  When the record cites an original file, offers a link into the run's
 *  immutable evidence snapshot (hash-verified by the backend). */
export default function EvidenceReference({ runId, id }: { runId: string; id: string }) {
  const [open, setOpen] = useState(false);
  const [doc, setDoc] = useState<any>(null);
  const [err, setErr] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const [previewErr, setPreviewErr] = useState("");

  useEffect(() => {
    if (open && doc === null && !err) {
      api.evidence(runId, id).then(setDoc)
        .catch((e) => setErr(e?.message ?? String(e)));
    }
  }, [open, runId, id]);

  const src = sourcePath(doc);
  const row = doc?.source_row;
  const sha = doc?.file_sha256 ?? doc?.sha256;
  const isCsv = /\.csv$/i.test(src);

  async function viewRow() {
    setPreviewErr(""); setPreview(null);
    try {
      // source_row is the 1-based data row; the backend's ?row= counts CSV
      // lines including the header, so data row N is line N+1.
      setPreview(await api.sourceRowPreview(runId, src, Number(row) + 1));
    } catch (e: any) {
      setPreviewErr(e?.message ?? String(e));
    }
  }

  return (
    <div className="evidence-ref">
      <button className="link" onClick={() => setOpen(!open)}>{id}</button>
      {open && (
        <div className="evidence-doc">
          {err || <pre>{JSON.stringify(doc, null, 2)}</pre>}
          {src && (
            <p className="hint">
              Original file: <code>{src}</code>
              {row ? ` · source row ${row}` : ""}
              {sha ? ` · SHA-256 ${String(sha).slice(0, 12)}…` : ""}
              {" — "}
              <button className="link" onClick={() =>
                openSource(runId, src).catch((e) =>
                  setPreviewErr(e?.message ?? String(e)))}>
                view original file</button>
              {isCsv && row ? (
                <>{" "}·{" "}
                <button className="link" onClick={viewRow}>
                  view source row</button></>
              ) : null}
              {" "}(served from the immutable audit snapshot)
            </p>
          )}
          {previewErr && <p className="error">{previewErr}</p>}
          {preview && (
            <pre className="evidence-doc">
              {JSON.stringify(preview.fields ?? preview, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
