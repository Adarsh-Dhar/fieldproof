import { useState } from "react";
import { api, currentReviewerName, isSessionUser,
         type EvidenceRequest, type RunRef }
  from "../../api/client";
import ReviewerIdentity from "./ReviewerIdentity";
import {
  canFulfilRequest, errorMessage, parseEvidenceIds,
  requestEvents, requestStatusLabel,
} from "../../api/reviewUtils";
import EvidenceReference from "../EvidenceReference";
import StatusBadge from "../StatusBadge";

/** Evidence request history for a run, with fulfilment for open requests. */
export default function EvidenceRequestList({ runId, requests, runs,
                                               onChanged }: {
  runId: string;
  requests: EvidenceRequest[];
  runs: RunRef[];
  onChanged: () => void;
}) {
  const sessionUser = isSessionUser();
  const [fulfilFor, setFulfilFor] = useState("");
  const [form, setForm] = useState({ submission_run_id: "",
    evidence_text: "", reviewer: currentReviewerName(), note: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");

  async function fulfil(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(""); setOk("");
    try {
      const body: Parameters<typeof api.fulfillEvidenceRequest>[2] = {
        submission_run_id: form.submission_run_id,
        evidence_ids: parseEvidenceIds(form.evidence_text),
        note: form.note,
      };
      if (!sessionUser) body.reviewer = form.reviewer;
      const r = await api.fulfillEvidenceRequest(runId, fulfilFor, body);
      setOk(`Request fulfilled from run ${form.submission_run_id}.`);
      setFulfilFor("");
      setForm({ submission_run_id: "", evidence_text: "",
                reviewer: currentReviewerName(), note: "" });
      onChanged();
      void r;
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  if (!requests.length) {
    return <p className="hint">No evidence requests recorded for this run.</p>;
  }

  return (
    <div>
      {err && <p className="error">{err}</p>}
      {ok && <p className="ok">{ok}</p>}
      {requests.map((r) => (
        <div key={r.id} className="finding">
          <div className="finding-head">
            <code>{r.id.slice(0, 8)}</code>{" "}
            <StatusBadge value={r.status === "fulfilled" ? "passed" : "open"} />{" "}
            <span className="hint">{requestStatusLabel(r.status)}</span>{" "}
            <span className="rule">{String(r.request_type).replace(/_/g, " ")}</span>{" "}
            <span className="node">finding {r.finding_id}</span>
          </div>
          <p>{r.description}</p>
          <p className="hint">
            requested by {r.reviewer}
            {r.requested_from ? ` from ${r.requested_from}` : ""}
            {" · created "}{r.created_at}
            {r.due_date ? ` · due ${r.due_date}` : ""}
          </p>
          {r.status === "fulfilled" && (
            <p className="hint">
              fulfilled by {r.fulfilled_by} at {r.fulfilled_at} from run{" "}
              <code>{r.submission_run_id}</code>
              {r.fulfil_note ? ` — ${r.fulfil_note}` : ""}
            </p>
          )}
          {!!r.evidence_ids?.length && (
            <div className="evidence">
              <span className="ev-label">supplied evidence: </span>
              {r.evidence_ids.map((e) => (
                <EvidenceReference key={e}
                  runId={r.submission_api_run_id
                         || r.submission_run_id || runId} id={e} />
              ))}
            </div>
          )}
          {requestEvents(r).length > 0 && (
            <details>
              <summary className="hint">event history
                ({requestEvents(r).length})</summary>
              <ul className="plain">
                {requestEvents(r).map((ev) => (
                  <li key={ev.event_id} className="hint">
                    {ev.timestamp} — {ev.event}
                    {ev.reviewer ? ` by ${ev.reviewer}` : ""}
                    {ev.submission_run_id
                      ? ` (submission run ${ev.submission_run_id})` : ""}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {canFulfilRequest(r) && fulfilFor !== r.id && (
            <button className="link" onClick={() => {
              setFulfilFor(r.id);
              setForm({ ...form, submission_run_id: "" });
            }}>Fulfil with later-run evidence</button>
          )}
          {canFulfilRequest(r) && fulfilFor === r.id && (
            <form onSubmit={fulfil} className="review-form">
              <p className="hint">
                Link evidence supplied by a later audit run of this project.
                This does not resolve the finding by itself.
              </p>
              {sessionUser && <ReviewerIdentity />}
              <div className="row">
                <label>Submission run
                  <select required value={form.submission_run_id}
                    onChange={(e) => setForm({ ...form,
                      submission_run_id: e.target.value })}>
                    <option value="">— choose —</option>
                    {runs.map((run) => (
                      <option key={run.api_run_id} value={run.api_run_id}>
                        {run.run_id || run.api_run_id} ({run.status})
                      </option>
                    ))}
                  </select>
                </label>
                {!sessionUser && (
                  <label>Reviewer
                    <input value={form.reviewer}
                      placeholder="required for service/dev sessions"
                      onChange={(e) => setForm({ ...form,
                        reviewer: e.target.value })} />
                  </label>
                )}
              </div>
              <label>Evidence IDs (comma separated)
                <input required value={form.evidence_text}
                  placeholder="EV-1, EV-2"
                  onChange={(e) => setForm({ ...form,
                    evidence_text: e.target.value })} />
              </label>
              <label>Note
                <input required value={form.note}
                  onChange={(e) => setForm({ ...form, note: e.target.value })} />
              </label>
              <button type="submit" disabled={busy}>
                {busy ? "Fulfilling…" : "Record fulfilment"}
              </button>{" "}
              <button type="button" className="link"
                onClick={() => setFulfilFor("")}>cancel</button>
            </form>
          )}
        </div>
      ))}
    </div>
  );
}
