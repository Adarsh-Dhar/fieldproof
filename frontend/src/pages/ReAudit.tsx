import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useSelection } from "../api/selection";

export default function ReAudit() {
  const { project, runId, runs, chooseRun, Selectors } = useSelection();
  const [offline, setOffline] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();

  async function start() {
    if (!runId) return;
    setBusy(true); setErr("");
    try {
      const r: any = await api.reaudit(runId, offline);
      // refresh run list then select the new run
      if (project) {
        const rs = await api.projectRuns(project);
        chooseRun(rs.length ? rs[rs.length - 1].api_run_id : r.run_id);
      } else {
        chooseRun(r.run_id);
      }
      nav("/report");
    } catch (e: any) { setErr(String(e.message ?? e)); }
    finally { setBusy(false); }
  }

  return (
    <section>
      <h1>Re-audit</h1>
      <Selectors />
      <div className="card">
        <p>Re-audit re-ingests the project's current evidence files and compares
          findings against the previous decided run. Upload corrected evidence
          first (Evidence upload page), then start the re-audit.</p>
        <p>Runs for this project: {runs.length}</p>
        <label className="inline">
          <input type="checkbox" checked={offline}
            onChange={(e) => setOffline(e.target.checked)} />
          Offline mode (scripted model)
        </label>
        <button onClick={start} disabled={!runId || busy}>
          {busy ? "Starting…" : "Start re-audit"}
        </button>
        {err && <p className="error">{err}</p>}
      </div>
    </section>
  );
}
