import { useCallback, useEffect, useRef, useState } from "react";
import { api, type RunStatus } from "../api/client";
import { useSelection } from "../api/selection";
import AgentProgress from "../components/AgentProgress";
import StatusBadge from "../components/StatusBadge";

export default function AuditExecution() {
  const { project, runId, chooseRun, Selectors } = useSelection();
  const [offline, setOffline] = useState(false);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [err, setErr] = useState("");
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const poll = useCallback(async (id: string) => {
    try {
      const s = await api.runStatus(id);
      setStatus(s);
      if (s.finished || s.error) {
        if (timer.current) clearInterval(timer.current);
        timer.current = null;
      }
    } catch (e: any) { setErr(String(e.message ?? e)); }
  }, []);

  useEffect(() => {
    if (!runId) { setStatus(null); return; }
    poll(runId);
    timer.current = setInterval(() => poll(runId), 2500);
    return () => { if (timer.current) clearInterval(timer.current); };
  }, [runId, poll]);

  async function start() {
    if (!project) return;
    setErr("");
    try {
      const r: any = await api.startRun(project, offline);
      chooseRun(r.run_id);
    } catch (e: any) { setErr(String(e.message ?? e)); }
  }

  return (
    <section>
      <h1>Audit execution</h1>
      <Selectors />
      <div className="card">
        <label className="inline">
          <input type="checkbox" checked={offline}
            onChange={(e) => setOffline(e.target.checked)} />
          Offline mode (scripted model — clearly labelled, not AI judgement)
        </label>
        <button onClick={start} disabled={!project}>Start audit</button>
        {err && <p className="error">{err}</p>}
      </div>
      {status && (
        <div className="card">
          <h2>Run <code>{status.run_id}</code></h2>
          <p>
            finished: <strong>{String(status.finished)}</strong> ·
            awaiting approval: <strong>{String(!!status.awaiting_approval)}</strong> ·
            claims: {status.claims ?? "—"} · findings: {status.findings ?? "—"}
          </p>
          {status.error && <p className="error">{status.error}</p>}
          {status.awaiting_approval && status.approval_message && (
            <pre className="approval-msg">{status.approval_message}</pre>
          )}
          <AgentProgress status={status} />
          {status.approval && status.approval.decision && (
            <p>Decision: <StatusBadge value={status.approval.decision} /></p>
          )}
        </div>
      )}
    </section>
  );
}
