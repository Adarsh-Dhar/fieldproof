import { useEffect, useRef, useState } from "react";
import { api, ApiError, currentReviewerName, getCurrentUser,
         getToken, isSessionUser,
         type RunStatus } from "../api/client";
import { useSelection } from "../api/selection";
import StatusBadge from "../components/StatusBadge";
import ReviewerIdentity from "../components/review/ReviewerIdentity";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";

export default function Approval() {
  const { runId, Selectors } = useSelection();
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [form, setForm] = useState({ decision: "approve",
    reviewer: currentReviewerName(), comment: "", acknowledge: false });
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const sessionUser = isSessionUser();
  // A stored token without a user record means the shared service key —
  // approvals from it are refused by the backend.
  const serviceSession = !sessionUser && !!getToken();

  // Poll while a run is selected so the page notices when the audit pauses
  // for approval (or finishes) without a manual refresh.
  useEffect(() => {
    setStatus(null); setMsg(""); setErr("");
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    if (!runId) return;
    const poll = () => api.runStatus(runId!).then((s) => {
      setStatus(s);
      if (s.finished || s.error || (s.approval?.decision && s.approval.decision !== "pending")) {
        if (timer.current) { clearInterval(timer.current); timer.current = null; }
      }
    }).catch((e) => {
      setErr(e instanceof ApiError ? e.message : String(e?.message ?? e));
      // A deleted/expired run will 404 on every poll — stop instead of
      // hammering the API forever.
      if (e instanceof ApiError && e.status === 404 && timer.current) {
        clearInterval(timer.current);
        timer.current = null;
      }
    });
    poll();
    timer.current = setInterval(poll, 3000);
    return () => { if (timer.current) clearInterval(timer.current); };
  }, [runId]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    const body: Parameters<typeof api.submitApproval>[1] = {
      decision: form.decision, comment: form.comment,
      acknowledge: form.acknowledge,
    };
    if (!sessionUser) body.reviewer = form.reviewer;
    try {
      await api.submitApproval(runId!, body);
      setMsg("Approval submitted — the audit will resume and finish.");
      setTimeout(() => api.runStatus(runId!).then(setStatus)
        .catch((e) => setErr(String(e?.message ?? e))), 3000);
    } catch (ex: any) { setErr(String(ex.message ?? ex)); }
  }

  const decided = status?.approval?.decision && status.approval.decision !== "pending";
  const creds = getCurrentUser()?.credentials_status;

  return (
    <section>
      <PageHeader title="Human approval" />
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && status && (
        <Card>
          {status.awaiting_approval ? (
            <>
              <p>The audit is paused at the human-review step.</p>
              {status.approval_message &&
                <pre className="approval-msg">{status.approval_message}</pre>}
              {sessionUser && <ReviewerIdentity />}
              {serviceSession && (
                <p className="error">
                  This session is authenticated with the shared service
                  key, not an individual account. The server will refuse
                  approval — sign in as a verified reviewer instead.
                </p>
              )}
              {sessionUser && creds !== "verified" && (
                <p className="error">
                  Your professional credentials are{" "}
                  <strong>{creds || "unverified"}</strong>. Approval
                  requires a verified credential — ask an administrator to
                  verify them first.
                </p>
              )}
              <form onSubmit={submit}>
                <label>Decision
                  <select value={form.decision}
                    onChange={(e) => setForm({ ...form, decision: e.target.value })}>
                    <option value="approve">approve</option>
                    <option value="reject">reject</option>
                  </select>
                </label>
                {!sessionUser && (
                  <label>Reviewer name
                    <input value={form.reviewer}
                      placeholder="required for service/dev sessions"
                      onChange={(e) => setForm({ ...form, reviewer: e.target.value })} />
                    <span className="hint">For authenticated sessions the
                      server records your account identity.</span>
                  </label>
                )}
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
        </Card>
      )}
    </section>
  );
}
