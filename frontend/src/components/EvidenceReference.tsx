import { useEffect, useState } from "react";
import { api } from "../api/client";

/** Shows an evidence ID and lazily fetches the underlying record on expand. */
export default function EvidenceReference({ runId, id }: { runId: string; id: string }) {
  const [open, setOpen] = useState(false);
  const [doc, setDoc] = useState<any>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (open && doc === null && !err) {
      api.evidence(runId, id).then(setDoc)
        .catch((e) => setErr(e?.message ?? String(e)));
    }
  }, [open, runId, id]);

  return (
    <div className="evidence-ref">
      <button className="link" onClick={() => setOpen(!open)}>{id}</button>
      {open && (
        <pre className="evidence-doc">
          {err || JSON.stringify(doc, null, 2)}
        </pre>
      )}
    </div>
  );
}
