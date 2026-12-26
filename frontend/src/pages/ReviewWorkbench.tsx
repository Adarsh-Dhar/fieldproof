import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api, currentReviewerName, isSessionUser,
  type Finding, type FindingDiff, type ReviewDecision,
  type ReviewWorkbenchData,
} from "../api/client";
import { useSelection } from "../api/selection";
import {
  canSubmitReview, decisionState, emptyReviewForm, errorMessage,
  filterQueue, queueItems, resolveEligible,
  reviewStateLabel, summarizeWorkbench, workbenchHref,
  type QueueItem, type ReviewFormState,
} from "../api/reviewUtils";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";
import EvidenceRequestForm from "../components/review/EvidenceRequestForm";
import ReviewerIdentity from "../components/review/ReviewerIdentity";
import EvidenceRequestList from "../components/review/EvidenceRequestList";
import RemediationProgressForm from "../components/review/RemediationProgressForm";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";

function findingOf(item: QueueItem | null): Finding | null {
  if (!item) return null;
  if (item.kind === "finding") return item.finding;
  return (item.diff.current_finding ?? item.diff.previous_finding) as
    Finding | null;
}

function diffOf(item: QueueItem | null,
                data: ReviewWorkbenchData | null): FindingDiff | null {
  if (!item || !data) return null;
  const id = item.kind === "comparison" ? item.diff.finding_id : item.id;
  return (data.comparison as any)?.finding_diffs
    ?.find((d: FindingDiff) => d.finding_id === id) ?? null;
}

export default function ReviewWorkbench() {
  const { runId, runs, Selectors, project } = useSelection();
  const [searchParams] = useSearchParams();
  const wantedFinding = searchParams.get("finding") ?? "";
  const wantedClaim = searchParams.get("claim") ?? "";
  const [data, setData] = useState<ReviewWorkbenchData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [sevFilter, setSevFilter] = useState("all");
  const [stateFilter, setStateFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [evidenceText, setEvidenceText] = useState("");
  const sessionUser = isSessionUser();
  const [form, setForm] = useState<ReviewFormState>({
    ...emptyReviewForm(), reviewer: currentReviewerName() });
  const [msg, setMsg] = useState("");
  const [formErr, setFormErr] = useState("");
  const findingParamApplied = useRef("");

  // The active run is owned by ProjectLayout (?run= → shared context);
  // this page only consumes it. ?finding= / ?claim= deep links select
  // queue items once the workbench data arrives.

  const load = () => {
    if (!runId) { setData(null); return; }
    setLoading(true); setError("");
    api.reviewWorkbench(runId)
      .then(setData)
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  };

  // Reset all selection/form state whenever the audit run changes.
  useEffect(() => {
    setData(null); setSelectedId(""); setQuery("");
    setSevFilter("all"); setStateFilter("all");
    setEvidenceText(""); setForm(emptyReviewForm());
    setMsg(""); setFormErr("");
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const items = useMemo(() => queueItems(data), [data]);
  const filtered = useMemo(
    () => filterQueue(items, data?.latest_reviews, {
      severity: sevFilter, state: stateFilter, query }),
    [items, data, sevFilter, stateFilter, query]);

  const selected = useMemo(
    () => items.find((i) => i.id === selectedId) ?? null,
    [items, selectedId]);
  const selFinding = findingOf(selected);
  const selDiff = diffOf(selected, data);
  const selState = selectedId
    ? decisionState(selectedId, data?.latest_reviews) : "awaiting";
  const selLatest = selectedId ? data?.latest_reviews?.[selectedId] : null;
  const selAction = selFinding
    ? data?.actions.find((a) => a.finding_id === selFinding.id) : null;
  const selResolveOk = resolveEligible(selDiff);

  // Apply ?finding= deep link once data arrives.
  useEffect(() => {
    if (!wantedFinding || !data) return;
    const key = `${runId}:${wantedFinding}`;
    if (findingParamApplied.current === key) return;
    if (items.some((i) => i.id === wantedFinding)) {
      findingParamApplied.current = key;
      setSelectedId(wantedFinding);
    }
  }, [data, items, wantedFinding, runId]);

  const sevCounts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const i of items) {
      const s = i.kind === "finding" ? i.finding.severity
                                      : i.diff.severity;
      c[s] = (c[s] ?? 0) + 1;
    }
    return c;
  }, [items]);

  const summary = summarizeWorkbench(data);

  function pick(item: QueueItem) {
    setSelectedId(item.id);
    setMsg(""); setFormErr(""); setEvidenceText("");
    setForm({ ...emptyReviewForm(),
              reviewer: form.reviewer || currentReviewerName() });
  }

  function toggleEvidence(id: string) {
    setForm((f) => ({
      ...f,
      evidence_ids: f.evidence_ids.includes(id)
        ? f.evidence_ids.filter((e) => e !== id) : [...f.evidence_ids, id],
    }));
  }

  async function submitReview(e: React.FormEvent) {
    e.preventDefault();
    setFormErr(""); setMsg("");
    const payload: Parameters<typeof api.submitFindingReview>[1] = {
      ...form,
      finding_id: selectedId,
      decision: form.decision as ReviewDecision,
      evidence_ids: [...form.evidence_ids, ...parseList(evidenceText)],
    };
    // Authenticated sessions: the server derives reviewer identity and
    // role from the token — never send self-declared overrides.
    if (sessionUser) {
      delete payload.reviewer;
      delete payload.declared_role;
    }
    const check = canSubmitReview(
      { ...form, decision: payload.decision,
        evidence_ids: payload.evidence_ids ?? [] },
      { resolveEligible: selResolveOk, findingId: selectedId,
        sessionUser });
    if (!check.ok) { setFormErr(check.errors.join(" ")); return; }
    try {
      await api.submitFindingReview(runId!, payload);
      setMsg(`Review recorded for ${selectedId}.`);
      setForm({ ...emptyReviewForm(),
                reviewer: currentReviewerName() });
      setEvidenceText("");
      load();
    } catch (ex) {
      setFormErr(errorMessage(ex));
    }
  }

  function parseList(text: string): string[] {
    return text.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean);
  }

  const reviewEvents = data?.review_events ?? [];
  const requests = (data?.evidence_requests ?? [])
    .filter((r) => !selectedId || r.finding_id === selectedId
                   || !selFinding);

  return (
    <section>
      <PageHeader title="Ecologist review workbench" />
      <p className="hint">
        Human finding review and evidence requests. Decisions are recorded
        against your authenticated FieldProof account and its verified
        professional credentials — self-declared roles are not accepted.
        Finding-level decisions never approve the audit itself.
      </p>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {loading && <p><span className="spinner" />Loading workbench…</p>}
      {error && <p className="error">Could not load workbench: {error}</p>}

      {runId && data && !loading && (
        <>
          {data.locked && (
            <Card className="rd-banner rd-banner-blocked">
              <strong>Locked:</strong> this audit has a final{" "}
              {data.approval?.decision} decision. Finding reviews are closed —
              start a re-audit to make further changes.
            </Card>
          )}

          {/* A. Review summary */}
          <Card title="Review summary">
            <div className="map-counts">
              <span>awaiting review <strong>{summary.awaiting_review}</strong></span>
              <span>confirmed <strong>{summary.confirmed}</strong></span>
              <span>disputed <strong>{summary.disputed}</strong></span>
              <span>not applicable <strong>{summary.not_applicable}</strong></span>
              <span>resolved <strong>{summary.resolved}</strong></span>
              <span>evidence requests open{" "}
                <strong>{summary.evidence_requests_open}</strong></span>
              <span>comparison requires review{" "}
                <strong>{summary.comparison_requires_review}</strong></span>
            </div>
            {data.evidence_manifest_sha256 && (
              <p className="hint">
                evidence manifest{" "}
                <code>{data.evidence_manifest_sha256.slice(0, 16)}…</code>
              </p>
            )}
          </Card>

          {!!data.claims_requiring_review?.length && (
            <Card title="Claims requiring human review">
              <p className="hint">
                AI adversarial review flagged these claims; AI challenge
                results are preserved separately on the Claim review page.{" "}
                <Link to={`/claims?run=${encodeURIComponent(runId)}`}>
                  Open claim review</Link>
              </p>
              <ul className="plain">
                {data.claims_requiring_review.map((cid) => (
                  <li key={cid}>
                    <StatusBadge value="review_required" />{" "}
                    <code>{cid}</code>{" "}
                    <Link to={workbenchHref(runId!, { claim: cid })}>
                      inspect in workbench</Link>
                  </li>
                ))}
              </ul>
              {wantedClaim && (
                <p className="ok">Claim <code>{wantedClaim}</code> flagged
                  for human review.</p>
              )}
            </Card>
          )}

          {/* B. Review queue */}
          <Card title={`Review queue (${filtered.length})`}>
            <div className="row">
              <label>Severity
                <select value={sevFilter}
                  onChange={(e) => setSevFilter(e.target.value)}>
                  <option value="all">all</option>
                  {["critical", "high", "medium", "low"].map((s) => (
                    <option key={s} value={s}>
                      {s}{sevCounts[s] ? ` (${sevCounts[s]})` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <label>Decision state
                <select value={stateFilter}
                  onChange={(e) => setStateFilter(e.target.value)}>
                  <option value="all">all</option>
                  <option value="awaiting">awaiting review</option>
                  <option value="confirm">confirmed</option>
                  <option value="dispute">disputed</option>
                  <option value="not_applicable">not applicable</option>
                  <option value="resolve">resolved by reviewer</option>
                </select>
              </label>
              <label>Search
                <input value={query} placeholder="finding id, subject, rule…"
                  onChange={(e) => setQuery(e.target.value)} />
              </label>
            </div>
            <div className="row" style={{ alignItems: "flex-start" }}>
              <div style={{ flex: 1, minWidth: 280 }}>
                {filtered.map((item) => {
                  const f = item.kind === "finding" ? item.finding
                    : (item.diff.current_finding ?? item.diff.previous_finding);
                  const state = decisionState(item.id, data.latest_reviews);
                  return (
                    <button key={item.id}
                      className={`link trace-item${item.id === selectedId ? " active" : ""}`}
                      style={{ display: "flex", width: "100%",
                               textAlign: "left" }}
                      onClick={() => pick(item)}>
                      <code>{item.id}</code>{" "}
                      <StatusBadge value={f?.severity ?? "low"} />{" "}
                      <StatusBadge value={state} />{" "}
                      <span className="hint">
                        {item.kind === "comparison"
                          ? `comparison · ${item.diff.outcome}` : "finding"}
                        {" · "}{f?.subject ?? ""}
                      </span>
                    </button>
                  );
                })}
                {!filtered.length && <p className="hint">No findings match.</p>}
              </div>

              {/* C. Finding detail */}
              <div style={{ flex: 2, minWidth: 320 }}>
                {selected && selFinding ? (
                  <div className="finding">
                    <div className="finding-head">
                      <code>{selectedId}</code>{" "}
                      <StatusBadge value={selFinding.severity} />{" "}
                      <StatusBadge value={selState} />{" "}
                      {selDiff && (
                        <StatusBadge value={selDiff.outcome} />)}
                      <span className="rule">
                        {selFinding.rule_title || selFinding.rule}</span>{" "}
                      <span className="node">
                        {selFinding.node} · {selFinding.subject}
                      </span>
                    </div>
                    <p>{selFinding.message}</p>
                    {selDiff?.reason && (
                      <p className="hint">comparison: {selDiff.reason}</p>)}
                    {!!selFinding.evidence?.length && (
                      <div className="evidence">
                        <span className="ev-label">evidence: </span>
                        {selFinding.evidence.map((e) => (
                          <EvidenceReference key={e} runId={runId!} id={e} />
                        ))}
                      </div>
                    )}
                    {selAction && (
                      <p className="action">
                        → {selAction.type}{" "}
                        <StatusBadge value={selAction.status ?? "proposed"} />
                        {selAction.closing_test
                          ? ` · closes when: ${selAction.closing_test}` : ""}
                      </p>
                    )}
                    <p className="hint">
                      <Link to={`/map?run=${encodeURIComponent(runId!)}`}>
                        Evidence map</Link>
                      {" · "}
                      <Link to={`/trace?run=${encodeURIComponent(runId!)}`}>
                        Traceability</Link>
                      {" · "}
                      <Link to={workbenchHref(runId!,
                        { finding: selectedId })}>
                        permalink</Link>
                    </p>
                  </div>
                ) : (
                  <p className="hint">Select a finding to review it.</p>
                )}
              </div>
            </div>
          </Card>

          {selected && selFinding && (
            <>
              {!data.locked && (
              /* D. Reviewer form */
              <Card title={`Record review decision — ${selectedId}`}>
                <p className="hint">
                  Latest decision:{" "}
                  <strong>{reviewStateLabel(selState)}</strong>
                  {selLatest && (
                    <> by {selLatest.reviewer} at {selLatest.timestamp}</>)}
                  {" — the original finding record is never modified; every decision is appended to the review history."}
                </p>
                {selResolveOk && (
                  <p className="hint">
                    This disappeared AI-only baseline finding is eligible
                    for a resolve disposition. It still requires at least one
                    evidence reference from this run.
                  </p>
                )}
                {sessionUser && <ReviewerIdentity />}
                <form onSubmit={submitReview} className="review-form">
                  <div className="row">
                    <label>Decision
                      <select value={form.decision}
                        onChange={(e) => setForm({ ...form,
                          decision: e.target.value })}>
                        <option value="confirm">confirm</option>
                        <option value="dispute">dispute</option>
                        <option value="not_applicable">not applicable</option>
                        <option value="resolve"
                          disabled={!selResolveOk}>
                          resolve{selResolveOk ? "" : " (unavailable)"}
                        </option>
                      </select>
                    </label>
                    {!sessionUser && (
                      <>
                        <label>Reviewer name
                          <input value={form.reviewer}
                            placeholder="required for service/dev sessions"
                            onChange={(e) => setForm({ ...form,
                              reviewer: e.target.value })} />
                        </label>
                        <label>Self-declared role
                          <input value={form.declared_role}
                            placeholder="e.g. ecologist (not verified)"
                            onChange={(e) => setForm({ ...form,
                              declared_role: e.target.value })} />
                        </label>
                      </>
                    )}
                  </div>
                  <label>Rationale
                    <textarea rows={3} value={form.rationale}
                      placeholder={form.decision === "confirm"
                        ? "Basis for confirming (optional but recommended)…"
                        : "Required — explain the judgement…"}
                      onChange={(e) => setForm({ ...form,
                        rationale: e.target.value })} />
                  </label>
                  {!!selFinding.evidence?.length && (
                    <div className="evidence">
                      <span className="ev-label">cite finding evidence: </span>
                      {selFinding.evidence.map((e) => (
                        <button key={e} type="button"
                          className={`link${form.evidence_ids.includes(e) ? " ok" : ""}`}
                          onClick={() => toggleEvidence(e)}>{e}</button>
                      ))}
                    </div>
                  )}
                  <label>Additional evidence IDs (comma separated)
                    <input value={evidenceText}
                      placeholder="EV-1, P3-2…"
                      onChange={(e) => setEvidenceText(e.target.value)} />
                  </label>
                  <label className="inline">
                    <input type="checkbox" checked={form.acknowledge}
                      onChange={(e) => setForm({ ...form,
                        acknowledge: e.target.checked })} />
                    I acknowledge this records a human evidence-review
                    decision — not a scientific certification — and does not
                    approve the audit.
                  </label>
                  {formErr && <p className="error">{formErr}</p>}
                  {msg && <p className="ok">{msg}</p>}
                  <button type="submit">Submit review decision</button>
                </form>
              </Card>
              )}

              {/* E + F. Evidence requests — fulfilment stays available on
                  locked (approved/rejected) audits; only creation is closed. */}
              <Card title="Evidence requests">
                {data.locked && (
                  <p className="hint">
                    This audit is finalised: new review decisions and new
                    evidence requests require a re-audit, but existing
                    requests can still be fulfilled with evidence from a
                    later run.
                  </p>
                )}
                <EvidenceRequestList runId={runId!} requests={requests}
                  runs={runs} onChanged={load} />
                {!data.locked && (
                  <EvidenceRequestForm runId={runId!} findingId={selectedId}
                    onCreated={load} />
                )}
              </Card>

              {/* H. Remediation progress — human tracking of the proposed
                  action; never a manual resolution. */}
              {selAction && (
                <RemediationProgressForm runId={runId!} action={selAction}
                  onSaved={load} />
              )}
            </>
          )}

          {/* G. Human review history */}
          <Card title={`Human review history (${reviewEvents.length} events)`}>
            <p className="hint">
              Append-only. The latest decision per finding is shown first;
              earlier decisions remain in the event history.
            </p>
            {[...reviewEvents].reverse().map((ev) => (
              <div key={ev.event_id} className="finding">
                <div className="finding-head">
                  <code>{ev.finding_id}</code>{" "}
                  <StatusBadge value={ev.decision} />{" "}
                  <span className="node">
                    {ev.reviewer}{ev.declared_role
                      ? ` (${ev.declared_role})` : ""} · {ev.timestamp}
                  </span>
                </div>
                {ev.rationale && <p>{ev.rationale}</p>}
                {!!ev.evidence_ids?.length && (
                  <div className="evidence">
                    {ev.evidence_ids.map((e) => (
                      <EvidenceReference key={e} runId={runId!} id={e} />
                    ))}
                  </div>
                )}
              </div>
            ))}
            {!reviewEvents.length && (
              <p className="hint">No human review events yet.</p>)}
          </Card>
        </>
      )}
    </section>
  );
}
