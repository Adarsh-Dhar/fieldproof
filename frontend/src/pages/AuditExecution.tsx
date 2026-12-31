import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, type LlmKeyStatus, type ProjectReadiness,
         type RunStatus } from "../api/client";
import { useSelection } from "../api/selection";
import { useAuth } from "../context/AuthContext";
import AgentProgress from "../components/AgentProgress";
import AgentExecutionTrace from "../components/AgentExecutionTrace";
import StatusBadge from "../components/StatusBadge";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Button from "../components/ui/Button";
import Modal from "../components/ui/Modal";
import { auditBlocked, startDisabled, startErrorMessage,
         warningsNeedAck } from "./auditGate";

const READINESS_LABEL = {
  ready: "Ready",
  ready_with_warnings: "Ready with warnings",
  blocked: "Blocked",
} as const;

export default function AuditExecution() {
  const { project, runId, chooseRun, refreshRuns, Selectors } = useSelection();
  const { can } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [offline, setOffline] = useState(false);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [ackWarnings, setAckWarnings] = useState(false);
  const [ackManifestSha, setAckManifestSha] = useState("");
  const [err, setErr] = useState("");
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [llmKey, setLlmKey] = useState<LlmKeyStatus | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const poll = useCallback(async (id: string) => {
    try {
      const s = await api.runStatus(id);
      setStatus(s);
      if (s.finished || s.error) {
        if (timer.current) clearInterval(timer.current);
        timer.current = null;
      }
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e?.message ?? e));
      // A deleted/expired run will 404 on every poll — stop instead of
      // hammering the API forever.
      if (e instanceof ApiError && e.status === 404 && timer.current) {
        clearInterval(timer.current);
        timer.current = null;
      }
    }
  }, []);

  useEffect(() => {
    if (!runId) { setStatus(null); return; }
    poll(runId);
    timer.current = setInterval(() => poll(runId), 2500);
    return () => { if (timer.current) clearInterval(timer.current); };
  }, [runId, poll]);

  // Live audits need a Gemini credential (personal BYOK, deployment key or
  // GOOGLE_API_KEY). Surface that early instead of failing mid-run. Fetched
  // once on mount — `can` is a new closure every render.
  const canRunAudit = can("audits.run");
  useEffect(() => {
    if (!canRunAudit) return;
    api.llmKeyStatus().then(setLlmKey).catch(() => setLlmKey(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Readiness is fetched per project and re-fetched immediately before an
  // audit starts, so a stale manifest can never gate (or unblock) a run.
  useEffect(() => {
    setReadiness(null);
    setAckWarnings(false);
    setAckManifestSha("");
    if (!project) return;
    api.readiness(project).then(setReadiness).catch(() => setReadiness(null));
  }, [project]);

  // The acknowledgement is bound to one evidence manifest: if the displayed
  // readiness hash changes (evidence edited), the old acknowledgement is
  // invalid and must be given again.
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
    if (!project) return;
    setErr("");
    let r: ProjectReadiness;
    try {
      r = await api.readiness(project);   // fresh check — never stale
      setReadiness(r);
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e?.message ?? e));
      return;
    }
    if (auditBlocked(r)) {
      setErr(startErrorMessage(undefined, r));
      return;
    }
    const validAck = ackWarnings && ackManifestSha === r.manifest_sha256;
    if (warningsNeedAck(r) && !validAck) {
      setAckWarnings(false);
      setAckManifestSha("");
      setErr(
        "The evidence changed or readiness was refreshed. " +
        "Review the current warnings and acknowledge them again.");
      return;
    }
    try {
      const res: any = await api.startRun(
        project, offline, validAck ? r.manifest_sha256 : undefined);
      // Re-sync everything that identifies "the current audit": the
      // shared run list (selectors, deep-link validation), the selected
      // run, and the ?run= URL param. Without this the app keeps showing
      // the previous run until a manual refresh.
      await refreshRuns();
      chooseRun(res.run_id);
      const next = new URLSearchParams(searchParams);
      next.set("run", res.run_id);
      // Run-scoped filters from the previous audit must not leak into
      // the new run's findings/claims views.
      for (const k of ["finding", "severity", "verdict", "tracking", "claim"])
        next.delete(k);
      setSearchParams(next, { replace: true });
    } catch (e: any) {
      if (e instanceof ApiError &&
          (e.code === "READINESS_BLOCKED" || e.code === "READINESS_ACK_REQUIRED")) {
        setErr(startErrorMessage(e.code, r));
        api.readiness(project).then(setReadiness).catch(() => {});
      } else {
        setErr(String(e.message ?? e));
      }
    }
  }

  const auditCancelled = !!status?.cancel_requested && !!status?.finished;
  const cancelPending = !!status?.cancel_requested && !status?.finished;
  const canCancel = !!status && !status.finished && !status.error &&
    !status.awaiting_approval && !status.cancel_requested &&
    can("audits.run");

  async function cancel() {
    const id = status?.api_run_id || runId;
    if (!id) return;
    setErr("");
    setCancelling(true);
    try {
      await api.cancelRun(id);
      setCancelOpen(false);
      // Keep polling — the run stays "live" until the worker unwinds.
      poll(id);
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e?.message ?? e));
    } finally {
      setCancelling(false);
    }
  }

  return (
    <section>
      <PageHeader title="Audit execution" />
      <Selectors />
      <Card title="Start a new audit">
        {project && readiness && (
          <p className="hint" style={{ marginTop: 0 }}>
            Evidence readiness:{" "}
            <strong>{READINESS_LABEL[readiness.status]}</strong>
            {" "}({readiness.summary.warnings} warning
            {readiness.summary.warnings === 1 ? "" : "s"}
            {readiness.summary.blockers
              ? `, ${readiness.summary.blockers} blocker(s)` : ""})
            {" — "}
            <Link to="/readiness">review evidence readiness</Link>
          </p>
        )}
        {readiness?.status === "ready_with_warnings" && (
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
          Offline mode (scripted model — clearly labelled, not AI judgement)
        </label>
        {!offline && llmKey && !llmKey.configured && (
          <p className="hint">
            No Gemini API key configured — live audits cannot start. Add
            your own key in <Link to="/settings">Settings</Link>, or tick
            Offline mode for a scripted run.
          </p>
        )}
        <button onClick={start}
                disabled={!can("audits.run") || !project ||
                          startDisabled(readiness, warningsAcknowledged)}>
          Start audit
        </button>
        {!can("audits.run") &&
          <p className="hint">Your role cannot start audits — ask a
            project manager.</p>}
        {err && <p className="error">{err}</p>}
      </Card>
      {status && (
        <Card title={<>Run <code>{status.run_id}</code></>}>
          {auditCancelled && (
            <p className="running-banner">
              <span>
                <strong>Audit cancelled.</strong> Execution was stopped by a
                user request. Completed stages and partial findings are
                preserved in the execution history; start a new audit to
                rerun the assessment.
              </span>
            </p>
          )}
          {cancelPending && (
            <p className="running-banner">
              <span>
                <strong>Cancellation requested.</strong> Stopping remaining
                agents and stages — this view updates automatically.
              </span>
            </p>
          )}
          {!status.finished && !status.error && !status.awaiting_approval &&
            !cancelPending && (
            <p className="running-banner">
              <span className="spinner" />
              <span>
                <strong>Audit in progress.</strong> The audit is working
                through its stages — this can take several minutes.
                This view updates automatically.
              </span>
            </p>
          )}
          {status.awaiting_approval && !status.finished && (
            <p className="running-banner approval-wait">
              <span>
                <strong>Waiting for your approval.</strong> The audit has
                finished — review the draft report and approve or reject it
                on the Approval page.
              </span>
            </p>
          )}
          <p>
            finished: <strong>{String(status.finished)}</strong> ·
            awaiting approval: <strong>{String(!!status.awaiting_approval)}</strong> ·
            mode: <strong>{status.offline ? "offline (scripted)" : "live"}</strong> ·
            claims: {status.claims ?? "—"} · findings: {status.findings ?? "—"}
          </p>
          {status.error && <p className="error">{status.error}</p>}
          {canCancel && (
            <p>
              <Button variant="danger" size="sm"
                onClick={() => setCancelOpen(true)}>
                Cancel audit
              </Button>
            </p>
          )}
          {status.awaiting_approval && status.approval_message && (
            <pre className="approval-msg">{status.approval_message}</pre>
          )}
          <AgentProgress status={status} />
          {(status.api_run_id || runId) && (
            <AgentExecutionTrace runId={status.api_run_id || runId!} status={status} />
          )}
          {status.approval && status.approval.decision && (
            <p>Decision: <StatusBadge value={status.approval.decision} /></p>
          )}
        </Card>
      )}
      <Modal open={cancelOpen}
        onClose={() => { if (!cancelling) setCancelOpen(false); }}
        title="Cancel this audit?"
        footer={<>
          <Button variant="secondary" disabled={cancelling}
            onClick={() => setCancelOpen(false)}>Keep running</Button>
          <Button variant="danger" disabled={cancelling}
            onClick={cancel}>
            {cancelling ? "Cancelling…" : "Confirm cancellation"}
          </Button>
        </>}>
        <p>
          Stopping this execution will prevent remaining agents and stages
          from running. Work completed so far will be preserved, but the
          audit will not produce a completed approval-ready result.
        </p>
      </Modal>
    </section>
  );
}
