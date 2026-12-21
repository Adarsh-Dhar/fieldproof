import { useEffect, useState } from "react";
import { api, type RunStatus } from "../api/client";
import { useSelection } from "../api/selection";
import StatusBadge from "../components/StatusBadge";

export default function Approval() {
  const { runId, Selectors } = useSelection();
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [form, setForm] = useState({ decision: "approve", reviewer: "",
    comment: "", acknowledge: false });
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    setStatus(null); setMsg("");
    if (runId) api.runStatus(runId).then(setStatus).catch(() => {});
  }, [runId]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      await api.submitApproval(runId!, form);
      setMsg("Approval submitted — the audit will resume and finish.");
      setTimeout(() => api.runStatus(runId!).then(setStatus).catch(() => {}), 3000);
    } catch (ex: any) { setErr(String(ex.message ?? ex)); }
  }

  const decided = status?.approval?.decision && status.approval.decision !== "pending";

  return (
    <section>
      <h1>Human approval</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && status && (
        <div className="card">
          {status.awaiting_approval ? (
            <>
              <p>The audit is paused at the human-review step.</p>
              {status.approval_message &&
                <pre className="approval-msg">{status.approval_message}</pre>}
              <form onSubmit={submit}>
                <label>Decision
                  <select value={form.decision}
                    onChange={(e) => setForm({ ...form, decision: e.target.value })}>
                    <option value="approve">approve</option>
                    <option value="reject">reject</option>
                  </select>
                </label>
                <label>Reviewer name
                  <input required value={form.reviewer}
                    onChange={(e) => setForm({ ...form, reviewer: e.target.value })} />
                </label>
                <label>Comment
                  <input value={form.comment}
                    onChange={(e) => setForm({ ...form, comment: e.target.value })} />
                </label>
                <label className="inline">
                  <input type="checkbox" checked={form.acknowledge}
                    onChange={(e) => setForm({ ...form, acknowledge: e.target.checked })} />
                  I acknowledge this is an evidence review, not a scientific certification
                </label>
                {err && <p className="error">{err}</p>}
                {msg && <p className="ok">{msg}</p>}
                <button type="submit">Submit decision</button>
              </form>
            </>
          ) : decided ? (
            <p>Decision recorded: <StatusBadge value={status.approval!.decision} />
              {status.approval!.reviewer ? ` by ${status.approval!.reviewer}` : ""}</p>
          ) : (
            <p>Run is <StatusBadge value={status.finished ? "finished" : "running"} />
              {" "}— not currently awaiting approval.</p>
          )}
        </div>
      )}
    </section>
  );
}
