import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, type ProjectReadiness } from "../api/client";
import { useSelection } from "../api/selection";
import { auditBlocked, startDisabled, startErrorMessage,
         warningsNeedAck } from "./auditGate";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";

export default function ReAudit() {
  const { project, runId, runs, chooseRun, Selectors } = useSelection();
  const [offline, setOffline] = useState(false);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [ackWarnings, setAckWarnings] = useState(false);
  const [ackManifestSha, setAckManifestSha] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();

  useEffect(() => {
    setReadiness(null);
    setAckWarnings(false);
    setAckManifestSha("");
    if (!project) return;
    api.readiness(project).then(setReadiness).catch(() => setReadiness(null));
  }, [project]);

  // Acknowledgement is bound to the displayed manifest hash; a changed
  // evidence set invalidates it.
  useEffect(() => {
    if (ackManifestSha && readiness?.manifest_sha256 &&
        ackManifestSha !== readiness.manifest_sha256) {
      setAckWarnings(false);
      setAckManifestSha("");
    }
  }, [readiness?.manifest_sha256, ackManifestSha]);

  const warningsAcknowledged =
    ackWarnings && !!readiness?.manifest_sha256 &&
    ackManifestSha === readiness.manifest_sha256;

  async function start() {
    if (!runId || !project) return;
    setBusy(true); setErr("");
    let fresh: ProjectReadiness;
    try {
      fresh = await api.readiness(project);
      setReadiness(fresh);
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e?.message ?? e));
      setBusy(false);
      return;
    }
    const validAck =
      ackWarnings && ackManifestSha === fresh.manifest_sha256;
    if (auditBlocked(fresh)) {
      setErr(startErrorMessage(undefined, fresh));
      setBusy(false);
      return;
    }
    if (warningsNeedAck(fresh) && !validAck) {
      setAckWarnings(false);
      setAckManifestSha("");
      setErr(
        "Evidence changed since the warnings were acknowledged. " +
        "Review readiness and acknowledge the current warnings.");
      setBusy(false);
      return;
    }
    try {
      const r: any = await api.reaudit(
        runId, offline, validAck ? fresh.manifest_sha256 : undefined);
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
      <PageHeader title="Re-audit" />
      <Selectors />
      <Card title="Re-audit">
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
              onChange={(e) => {
                const checked = e.target.checked;
                setAckWarnings(checked);
                setAckManifestSha(
                  checked ? readiness?.manifest_sha256 ?? "" : "");
              }} />
            I have reviewed the readiness warnings and want to proceed.
          </label>
        )}
        <label className="inline">
          <input type="checkbox" checked={offline}
            onChange={(e) => setOffline(e.target.checked)} />
          Offline mode (scripted model)
        </label>
        <button onClick={start}
                disabled={!runId || busy ||
                          startDisabled(readiness, warningsAcknowledged)}>
          {busy ? "Starting…" : "Start re-audit"}
        </button>
        {err && <p className="error">{err}</p>}
      </Card>
    </section>
  );
}
