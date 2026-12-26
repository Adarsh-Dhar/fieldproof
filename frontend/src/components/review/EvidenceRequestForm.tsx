import { useState } from "react";
import { api, currentReviewerName, isSessionUser,
         type EvidenceRequest, type EvidenceRequestType }
  from "../../api/client";
import { errorMessage } from "../../api/reviewUtils";
import ReviewerIdentity from "./ReviewerIdentity";

const TYPES: { value: EvidenceRequestType; label: string }[] = [
  { value: "supply_documentation", label: "Supply documentation" },
  { value: "correct_record", label: "Correct a record" },
  { value: "provide_clarification", label: "Provide clarification" },
  { value: "additional_survey", label: "Additional survey" },
  { value: "other", label: "Other" },
];

/** Create an evidence request against the selected finding. */
export default function EvidenceRequestForm({ runId, findingId,
                                               onCreated }: {
  runId: string;
  findingId: string;
  onCreated: (req: EvidenceRequest) => void;
}) {
  const sessionUser = isSessionUser();
  const [form, setForm] = useState({
    request_type: "supply_documentation" as EvidenceRequestType,
    description: "", requested_from: "", due_date: "",
    reviewer: currentReviewerName(),
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(""); setOk("");
    try {
      const body: Parameters<typeof api.createEvidenceRequest>[1] = {
        finding_id: findingId,
        request_type: form.request_type,
        description: form.description,
        requested_from: form.requested_from,
        due_date: form.due_date || undefined,
      };
      if (!sessionUser) body.reviewer = form.reviewer;
      const r = await api.createEvidenceRequest(runId, body);
      onCreated(r.request);
      setOk(`Evidence request ${r.request.id.slice(0, 8)} opened.`);
      setForm({ ...form, description: "", requested_from: "",
                due_date: "", reviewer: currentReviewerName() });
    } catch (ex) {
      setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="review-form">
      {sessionUser && <ReviewerIdentity />}
      <div className="row">
        <label>Request type
          <select value={form.request_type}
            onChange={(e) => setForm({ ...form,
              request_type: e.target.value as EvidenceRequestType })}>
            {TYPES.map((t) => <option key={t.value} value={t.value}>
              {t.label}</option>)}
          </select>
        </label>
        <label>Requested from
          <input value={form.requested_from} placeholder="e.g. site ecologist"
            onChange={(e) => setForm({ ...form,
              requested_from: e.target.value })} />
        </label>
        <label>Due date (optional)
          <input type="date" value={form.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })} />
        </label>
      </div>
      <label>What is needed
        <textarea required rows={3} value={form.description}
          placeholder="Describe the documentation or correction required…"
          onChange={(e) => setForm({ ...form,
            description: e.target.value })} />
      </label>
      {!sessionUser && (
        <label>Reviewer name
          <input value={form.reviewer}
            placeholder="required for service/dev sessions"
            onChange={(e) => setForm({ ...form, reviewer: e.target.value })} />
        </label>
      )}
      {err && <p className="error">{err}</p>}
      {ok && <p className="ok">{ok}</p>}
      <button type="submit" disabled={busy || !findingId}>
        {busy ? "Opening…" : "Open evidence request"}
      </button>
    </form>
  );
}
