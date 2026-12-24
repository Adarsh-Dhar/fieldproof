import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, type ProjectReadiness } from "../api/client";
import { useSelection } from "../api/selection";
import { startDisabled, startErrorMessage, warningsNeedAck }
  from "./auditGate";

export default function ReAudit() {
  const { project, runId, runs, chooseRun, Selectors } = useSelection();
  const [offline, setOffline] = useState(false);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [ackWarnings, setAckWarnings] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();

  useEffect(() => {
    setReadiness(null);
    setAckWarnings(false);
    if (!project) return;
    api.readiness(project).then(setReadiness).catch(() => setReadiness(null));
  }, [project]);

  async function start() {
    if (!runId) return;
    setBusy(true); setErr("");
    try {
      const r: any = await api.reaudit(runId, offline, ackWarnings);
      // refresh run list then select the new run
      if (project) {
        const rs = await api.projectRuns(project);
        chooseRun(rs.length ? rs[rs.length - 1].api_run_id : r.run_id);
      } else {
        chooseRun(r.run_id);
      }
      nav("/report");
    } catch (e: any) {
      if (e instanceof ApiError &&
          (e.code === "READINESS_BLOCKED" || e.code === "READINESS_ACK_REQUIRED")) {
        setErr(startErrorMessage(e.code, readiness));
        if (project) api.readiness(project).then(setReadiness).catch(() => {});
      } else {
        setErr(String(e.message ?? e));
      }
    } finally { setBusy(false); }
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
        {readiness && (
          <p className="hint">
            Evidence readiness: <strong>{readiness.status.replace(/_/g, " ")}</strong>
            {" "}({readiness.summary.warnings} warning(s),{" "}
            {readiness.summary.blockers} blocker(s))
          </p>
        )}
        {warningsNeedAck(readiness) && (
          <label className="inline">
            <input type="checkbox" checked={ackWarnings}
              onChange={(e) => setAckWarnings(e.target.checked)} />
            I have reviewed the readiness warnings and want to proceed.
          </label>
        )}
        <label className="inline">
          <input type="checkbox" checked={offline}
            onChange={(e) => setOffline(e.target.checked)} />
          Offline mode (scripted model)
        </label>
        <button onClick={start}
                disabled={!runId || busy || startDisabled(readiness, ackWarnings)}>
          {busy ? "Starting…" : "Start re-audit"}
        </button>
        {err && <p className="error">{err}</p>}
      </div>
    </section>
  );
}
