import { useState } from "react";
import { api, currentReviewerName, isSessionUser,
         type ActionItem, type ActionStatusBody }
  from "../../api/client";
import { errorMessage, parseEvidenceIds } from "../../api/reviewUtils";
import ReviewerIdentity from "./ReviewerIdentity";
import StatusBadge from "../StatusBadge";

const STATUSES: { value: ActionStatusBody["status"]; label: string }[] = [
  { value: "in_progress", label: "In progress" },
  { value: "awaiting_reaudit", label: "Awaiting re-audit" },
];

/** Record human remediation progress for an AI-proposed action.
 *
 *  This never marks the action resolved — only a successful re-audit
 *  closing test can do that. Progress is append-only on the backend.
 */
export default function RemediationProgressForm({ runId, action,
                                                   onSaved }: {
  runId: string;
  action: ActionItem;
  onSaved: () => void;
}) {
  const sessionUser = isSessionUser();
  const [form, setForm] = useState({
    status: "in_progress" as ActionStatusBody["status"],
    reviewer: currentReviewerName(), note: "", evidence_text: "",
    acknowledge: false,
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");

  const tracking = action.tracking_status ?? "proposed";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.acknowledge) {
      setErr("Acknowledge that this records remediation progress, not a "
             + "verified outcome.");
      return;
    }
    setBusy(true); setErr(""); setOk("");
    try {
      const body: ActionStatusBody = {
        status: form.status,
        note: form.note,
        evidence_ids: parseEvidenceIds(form.evidence_text),
        acknowledge: form.acknowledge,
      };
      if (!sessionUser) body.reviewer = form.reviewer;
      await api.updateActionStatus(runId, action.finding_id, body);
      setOk(`Remediation progress recorded for ${action.finding_id}.`);
      setForm({ ...form, reviewer: currentReviewerName(), note: "",
                evidence_text: "", acknowledge: false });
      onSaved();
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h2>Remediation progress — {action.finding_id}</h2>
      <p className="hint">
        Record human progress on the proposed action. The AI action itself is
        never modified, and only a successful re-audit closing test can
        resolve the finding — there is no manual "verified" state.{" "}
        Current tracking status:{" "}
        <StatusBadge value={tracking} />
        {action.tracking_reviewer
          ? ` by ${action.tracking_reviewer}` : ""}
        {action.tracking_timestamp
          ? ` at ${action.tracking_timestamp}` : ""}
      </p>
      {action.tracking_note && (
        <p className="hint">Latest note: {action.tracking_note}</p>
      )}
      {!!action.tracking_evidence_ids?.length && (
        <p className="hint">
          Cited evidence: {action.tracking_evidence_ids.join(", ")}
        </p>
      )}
      {sessionUser && <ReviewerIdentity />}
      <form onSubmit={submit} className="review-form">
        <div className="row">
          <label>Progress
            <select value={form.status}
              onChange={(e) => setForm({ ...form,
                status: e.target.value as ActionStatusBody["status"] })}>
              {STATUSES.map((s) => <option key={s.value} value={s.value}>
                {s.label}</option>)}
            </select>
          </label>
          {!sessionUser && (
            <label>Reviewer name
              <input value={form.reviewer}
                placeholder="required for service/dev sessions"
                onChange={(e) => setForm({ ...form,
                  reviewer: e.target.value })} />
            </label>
          )}
        </div>
        <label>Notes (required, minimum 10 characters)
          <textarea required minLength={10} rows={3} value={form.note}
            placeholder="What remediation work has been carried out…"
            onChange={(e) => setForm({ ...form, note: e.target.value })} />
        </label>
        <label>Supporting evidence IDs (optional, comma separated)
          <input value={form.evidence_text} placeholder="EV-1, P3-2…"
            onChange={(e) => setForm({ ...form,
              evidence_text: e.target.value })} />
        </label>
        <label className="inline">
          <input type="checkbox" checked={form.acknowledge}
            onChange={(e) => setForm({ ...form,
              acknowledge: e.target.checked })} />
          I acknowledge this records human remediation progress — not a
          verified outcome — and does not resolve the finding.
        </label>
        {err && <p className="error">{err}</p>}
        {ok && <p className="ok">{ok}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Recording…" : "Record remediation progress"}
        </button>
      </form>
    </div>
  );
}
