import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  type ClaimDeliberationHistory,
} from "../api/client";
import EvidenceReference from "./EvidenceReference";
import StatusBadge from "./StatusBadge";

function pretty(value?: string | null): string {
  if (!value) return "—";
  return value.replace(/_/g, " ");
}

function dateTime(value?: string): string {
  if (!value) return "Time not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function EvidenceList({ runId, ids }: { runId: string; ids?: string[] }) {
  if (!ids?.length) return <span className="claim-deliberation-muted">None recorded</span>;
  return (
    <div className="claim-deliberation-evidence">
      {ids.map((id) => <EvidenceReference key={id} runId={runId} id={id} />)}
    </div>
  );
}

export default function ClaimDeliberation({
  runId,
  claimId,
}: {
  runId: string;
  claimId: string;
}) {
  const [history, setHistory] = useState<ClaimDeliberationHistory | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    setHistory(null);
    api.claimHistory(runId, claimId)
      .then((result) => { if (active) setHistory(result); })
      .catch((e) => { if (active) setError(e?.message ?? String(e)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [runId, claimId]);

  if (loading) return <p className="hint">Loading claim deliberation history…</p>;
  if (error) return <p className="error">Could not load deliberation: {error}</p>;
  if (!history) return <p className="hint">No deliberation history is available.</p>;

  return (
    <div className="claim-deliberation-panel">
      <div className="claim-deliberation-header">
        <div>
          <strong>Claim deliberation</strong>
          <p className="claim-deliberation-muted">
            Append-only assessment history · {history.revisions.length} revision(s)
          </p>
        </div>
        <div className="claim-deliberation-header-badges">
          <StatusBadge value={history.history_complete ? "history_recorded" : "legacy_history"} />
          {history.current_review_status && (
            <StatusBadge value={`review_${history.current_review_status}`} />
          )}
        </div>
      </div>

      {!history.history_complete && (
        <p className="claim-deliberation-notice">
          This run predates versioned claim history. The current verdict and any
          retained adversarial/human review records are shown, but earlier model
          revisions cannot be reconstructed reliably.
        </p>
      )}
      {!history.human_review_access && (
        <p className="claim-deliberation-notice">
          Individual ecologist review decisions and rationales are restricted.
          AI deliberation remains visible.
        </p>
      )}
      {!history.evidence_request_access && (
        <p className="claim-deliberation-notice">
          Evidence-request details are restricted to users with evidence-request permission.
        </p>
      )}
      {!history.remediation_access && (
        <p className="claim-deliberation-notice">
          Human remediation notes and progress records are restricted to authorised project roles.
        </p>
      )}

      <section className="claim-deliberation-section">
        <h4>Chronological deliberation timeline</h4>
        {history.timeline.length === 0 ? (
          <p className="claim-deliberation-muted">No recorded assessment or review events.</p>
        ) : history.timeline.map((event) => (
          <article className="claim-deliberation-event" key={event.timeline_id}>
            <div className="finding-head">
              <strong>{pretty(event.event_type)}</strong>
              {event.event_type === "assessment" && <span className="node">Revision {event.version} · round {event.round}</span>}
              <StatusBadge value={event.status} />
              <span className="claim-deliberation-time">{dateTime(event.timestamp)}</span>
            </div>
            {event.event_type === "assessment" && (
              <>
                <p><strong>Proposed:</strong> {pretty(event.proposed_verdict)}{" → "}<strong>Final:</strong> {pretty(event.final_verdict)}</p>
                {event.reasoning && <p>{event.reasoning}</p>}
                {event.guardrail_events?.map((guard, index) => (
                  <p className="claim-deliberation-guard-event" key={guard.event_id || `${event.timeline_id}-g${index}`}>
                    <StatusBadge value={guard.status || "intervened"} />
                    <code>{pretty(guard.rule)}</code>
                    {pretty(guard.proposed_verdict)}{" → "}{pretty(guard.final_verdict)}
                  </p>
                ))}
              </>
            )}
            {event.event_type === "adversarial_review" && (
              <>
                {event.question && <p>{event.question}</p>}
                {event.reason_code && <p className="claim-deliberation-muted">Reason: {pretty(event.reason_code)}</p>}
              </>
            )}
            {event.event_type === "human_review" && (
              <>
                <p>{event.actor} · {event.actor_role || "role not recorded"}</p>
                {event.rationale && <p>{event.rationale}</p>}
              </>
            )}
            {event.event_type === "evidence_request" && <p>Evidence request {event.request_id}: {event.note || pretty(event.status)}</p>}
            {event.event_type === "remediation_progress" && <p>{event.actor}: {event.note}</p>}
            {event.evidence_ids?.length ? <EvidenceList runId={runId} ids={event.evidence_ids} /> : null}
            {event.invalid_evidence_ids?.length ? <p className="error">Invalid evidence IDs: {event.invalid_evidence_ids.join(", ")}</p> : null}
          </article>
        ))}
      </section>

      <section className="claim-deliberation-section">
        <h4>1. Original extracted claim</h4>
        <blockquote>{history.claim.quote}</blockquote>
        <p className="claim-deliberation-muted">
          {history.claim.claim_id} · {history.claim.type} · {history.claim.source_locator || `Page ${history.claim.page || "not recorded"}`}
        </p>
        {history.claim.source_file_id && (
          <p className="claim-deliberation-muted">
            Source document: <code>{history.claim.source_file_id}</code>
          </p>
        )}
      </section>

      <section className="claim-deliberation-section">
        <h4>2. Claim auditor revisions</h4>
        {history.revisions.length === 0 ? (
          <p className="claim-deliberation-muted">No versioned assessment was recorded for this run.</p>
        ) : history.revisions.map((revision) => (
          <article className="claim-deliberation-event" key={revision.revision_id}>
            <div className="finding-head">
              <strong>Revision {revision.version}</strong>
              <span className="node">Round {revision.round}</span>
              <StatusBadge value={revision.assessment_status} />
              <StatusBadge value={revision.final_verdict} />
              <span className="claim-deliberation-time">{dateTime(revision.timestamp)}</span>
            </div>
            <p>
              <strong>Proposed:</strong> {pretty(revision.proposed_verdict)}
              {" → "}
              <strong>Guarded:</strong> {pretty(revision.final_verdict)}
            </p>
            {revision.proposed_reasoning && (
              <div className="claim-deliberation-reasoning">
                <strong>Auditor reasoning</strong>
                <p>{revision.proposed_reasoning}</p>
              </div>
            )}
            {revision.final_reasoning && revision.final_reasoning !== revision.proposed_reasoning && (
              <div className="claim-deliberation-reasoning">
                <strong>Final reasoning after deterministic checks</strong>
                <p>{revision.final_reasoning}</p>
              </div>
            )}
            <div className="claim-deliberation-columns">
              <div>
                <strong>Evidence supporting</strong>
                <EvidenceList runId={runId} ids={revision.evidence_for} />
              </div>
              <div>
                <strong>Evidence against / limiting</strong>
                <EvidenceList runId={runId} ids={revision.evidence_against} />
              </div>
            </div>
            {revision.missing.length > 0 && (
              <div>
                <strong>Missing evidence</strong>
                <EvidenceList runId={runId} ids={revision.missing} />
              </div>
            )}
            {revision.safer_wording && <p className="safer">Safer wording: {revision.safer_wording}</p>}
            {revision.guardrail_events.length > 0 && (
              <div className="claim-deliberation-guardrails">
                <strong>Deterministic guardrail interventions</strong>
                {revision.guardrail_events.map((guard, index) => (
                  <div key={guard.event_id || `${revision.revision_id}-guard-${index}`}>
                    <StatusBadge value={guard.status || "intervened"} />
                    <code>{pretty(guard.rule)}</code>
                    <span>{pretty(guard.proposed_verdict)} → {pretty(guard.final_verdict)}</span>
                  </div>
                ))}
              </div>
            )}
          </article>
        ))}
      </section>

      <section className="claim-deliberation-section">
        <h4>3. Adversarial reviewer</h4>
        {history.adversarial_events.length === 0 && history.legacy_challenges.length === 0 ? (
          <p className="claim-deliberation-muted">No adversarial review event was retained.</p>
        ) : (
          <>
            {history.adversarial_events.map((event) => (
              <article className="claim-deliberation-event" key={event.event_id}>
                <div className="finding-head">
                  <strong>Review round {event.round}</strong>
                  <StatusBadge value={event.result} />
                  {event.challenge_reason && <StatusBadge value={event.challenge_reason} />}
                  {event.legacy_record && <StatusBadge value="legacy_record" />}
                  <span className="claim-deliberation-time">{dateTime(event.timestamp)}</span>
                </div>
                {event.question && <p>{event.question}</p>}
                {event.evidence_ids?.length ? (
                  <><strong>Review evidence</strong><EvidenceList runId={runId} ids={event.evidence_ids} /></>
                ) : null}
                {event.invalid_evidence_ids?.length ? (
                  <p className="error">Invalid cited IDs: {event.invalid_evidence_ids.join(", ")}</p>
                ) : null}
              </article>
            ))}
            {history.legacy_challenges.map((challenge) => (
              <article className="claim-deliberation-event" key={`legacy-${challenge.claim_id}-${challenge.round}`}>
                <div className="finding-head">
                  <strong>Retained challenge · round {challenge.round}</strong>
                  <StatusBadge value={challenge.challenge_reason || "challenged"} />
                </div>
                {challenge.question && <p>{challenge.question}</p>}
                <EvidenceList runId={runId} ids={challenge.evidence_ids} />
              </article>
            ))}
          </>
        )}
      </section>

      <section className="claim-deliberation-section">
        <h4>4. Human review and evidence requests</h4>
        {history.human_reviews.length === 0 && history.evidence_requests.length === 0 ? (
          <p className="claim-deliberation-muted">No accessible human finding decision or evidence request is linked to this claim.</p>
        ) : null}
        {history.human_reviews.map((event) => (
          <article className="claim-deliberation-event" key={event.event_id}>
            <div className="finding-head">
              <strong>{event.reviewer || "Reviewer"}</strong>
              <StatusBadge value={event.decision} />
              <span className="node">{event.actor_role || event.declared_role || "role not recorded"}</span>
              <span className="claim-deliberation-time">{dateTime(event.timestamp)}</span>
            </div>
            {event.rationale && <p>{event.rationale}</p>}
            <EvidenceList runId={runId} ids={event.evidence_ids} />
            <p className="claim-deliberation-muted">Finding: {event.finding_id}</p>
          </article>
        ))}
        {history.evidence_requests.map((request) => (
          <article className="claim-deliberation-event" key={request.id}>
            <div className="finding-head">
              <strong>Evidence request</strong>
              <StatusBadge value={request.status} />
              <span className="node">{pretty(request.request_type)}</span>
            </div>
            <p>{request.description}</p>
            {request.evidence_ids?.length ? <EvidenceList runId={request.submission_run_id || runId} ids={request.evidence_ids} /> : null}
          </article>
        ))}
        {history.evidence_request_events.map((event) => (
          <p className="claim-deliberation-muted" key={event.event_id}>
            Request {event.event}: {dateTime(event.timestamp)}
            {event.note ? ` · ${event.note}` : ""}
          </p>
        ))}
      </section>

      <section className="claim-deliberation-section">
        <h4>5. Evidence lineage</h4>
        {history.evidence_lineage.length === 0 ? (
          <p className="claim-deliberation-muted">No evidence references were recorded in the deliberation history.</p>
        ) : history.evidence_lineage.map((reference) => (
          <div className="claim-deliberation-lineage" key={`${reference.source_run_id}:${reference.evidence_id}`}>
            <div>
              {reference.exists ? (
                <EvidenceReference runId={reference.source_run_id} id={reference.evidence_id} />
              ) : (
                <><code>{reference.evidence_id}</code> <StatusBadge value="unresolved_reference" /></>
              )}
              <span className="claim-deliberation-relations">
                {reference.relationships.map(pretty).join(" · ")}
              </span>
            </div>
            <span className="claim-deliberation-muted">
              {reference.source_file || "Source file not available"}
              {reference.source_page != null ? ` · page ${reference.source_page}` : ""}
              {reference.source_row != null ? ` · row ${reference.source_row}` : ""}
              {reference.sha256 ? ` · SHA-256 ${reference.sha256.slice(0, 12)}…` : ""}
            </span>
          </div>
        ))}
      </section>

      <section className="claim-deliberation-section">
        <h4>6. Related findings and remediation</h4>
        {history.related_findings.length === 0 && history.remediation_actions.length === 0 ? (
          <p className="claim-deliberation-muted">No claim-specific finding or remediation action was generated.</p>
        ) : null}
        {history.related_findings.map((finding) => (
          <div className="claim-deliberation-event" key={finding.id}>
            <div className="finding-head">
              <Link to={`/findings?run=${encodeURIComponent(runId)}&finding=${encodeURIComponent(finding.id)}`}>{finding.id}</Link>
              <StatusBadge value={finding.severity} />
              <StatusBadge value={finding.status} />
            </div>
            <p>{finding.message}</p>
          </div>
        ))}
        {history.remediation_actions.map((action) => (
          <div className="claim-deliberation-event" key={action.finding_id}>
            <strong>{pretty(action.type)}</strong>
            <StatusBadge value={action.tracking?.status || action.status || "proposed"} />
            <p>{action.description}</p>
            {history.remediation_access && action.tracking?.note && (
              <p>{action.tracking.note}</p>
            )}
          </div>
        ))}
      </section>
    </div>
  );
}
