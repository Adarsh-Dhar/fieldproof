import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type ClaimVerdictPair, type Challenges } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import ClaimDeliberation from "../components/ClaimDeliberation";
import StatusBadge from "../components/StatusBadge";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";

export default function ClaimReview() {
  const { runId, Selectors } = useSelection();
  const [searchParams, setSearchParams] = useSearchParams();
  const verdictFilter = searchParams.get("verdict");
  const [pairs, setPairs] = useState<ClaimVerdictPair[]>([]);
  const [ch, setCh] = useState<Challenges | null>(null);
  const [err, setErr] = useState("");
  const [expandedClaims, setExpandedClaims] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setPairs([]); setCh(null); setErr(""); setExpandedClaims({});
    if (runId) {
      api.claims(runId).then(setPairs)
        .catch((e) => setErr(`Could not load claims: ${e.message}`));
      api.challenges(runId).then(setCh)
        .catch((e) => setErr(`Could not load review data: ${e.message}`));
    }
  }, [runId]);

  const visiblePairs = verdictFilter
    ? pairs.filter(({ verdict }) => verdict.verdict === verdictFilter)
    : pairs;

  return (
    <section>
      <PageHeader title="Claim review" />
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && (
        <Card title="Claims">
          {err && <p className="error">{err}</p>}
          {verdictFilter && (
            <p className="hint">
              Filtered to verdict <StatusBadge value={verdictFilter} />{" "}
              ({visiblePairs.length} of {pairs.length} claims){" "}
              <button type="button" className="link"
                onClick={() => {
                  const next = new URLSearchParams(searchParams);
                  next.delete("verdict");
                  setSearchParams(next);
                }}>Clear filter</button>
            </p>
          )}
          {visiblePairs.map(({ claim: c, verdict: v }) => (
            <div key={c.claim_id} className="claim">
              <div className="finding-head">
                <strong>{c.claim_id}</strong> <StatusBadge value={v.verdict} />{" "}
                <span className="node">{c.type} · {c.source_locator || `page ${c.page}`}</span>
                {v.disputed && <> <StatusBadge value="disputed" /></>}
                {v.human_review_required && <> <StatusBadge value="review_required" />{" "}
                  <Link to={`/workbench?run=${encodeURIComponent(runId)}&claim=${encodeURIComponent(c.claim_id)}`}>
                    review in workbench</Link></>}
              </div>
              <blockquote>{c.quote}</blockquote>
              {v.reasoning && <p className="reasoning">{v.reasoning}</p>}
              {(["evidence_for", "evidence_against", "missing"] as const).map((k) =>
                v[k]?.length ? (
                  <div key={k} className="evidence">
                    <span className="ev-label">{k.replace(/_/g, " ")}: </span>
                    {v[k].map((e) => (
                      <EvidenceReference key={e} runId={runId} id={e} />
                    ))}
                  </div>
                ) : null,
              )}
              {v.safer_wording && (
                <p className="safer">Supportable wording: {v.safer_wording}</p>
              )}
              <div className="claim-deliberation-toggle">
                <button
                  type="button"
                  className="secondary"
                  aria-expanded={!!expandedClaims[c.claim_id]}
                  onClick={() => setExpandedClaims((current) => ({
                    ...current,
                    [c.claim_id]: !current[c.claim_id],
                  }))}
                >
                  {expandedClaims[c.claim_id]
                    ? "Hide deliberation history"
                    : "View deliberation and evidence lineage"}
                </button>
              </div>
              {expandedClaims[c.claim_id] && (
                <ClaimDeliberation runId={runId} claimId={c.claim_id} />
              )}
            </div>
          ))}
          {!visiblePairs.length && (
            <p>{verdictFilter
              ? "No claims with this verdict in the selected run."
              : "No claims extracted — the audit is incomplete, not a pass."}</p>)}
        </Card>
      )}
      {ch && (ch.challenges.length > 0 || Object.keys(ch.review_status).length > 0) && (
        <Card title="Adversarial review">
          {Object.entries(ch.review_status).map(([cid, s]) => (
            <p key={cid}><strong>{cid}</strong> review: <StatusBadge value={s} /></p>
          ))}
          {ch.challenges.map((c, i) => (
            <div key={i} className="challenge">
              <strong>{c.claim_id}</strong> round {c.round}{" "}
              <StatusBadge value={c.challenge_reason || "challenge"} />
              <p>{c.question}</p>
              <div className="evidence">
                {c.evidence_ids.map((e) => (
                  <EvidenceReference key={e} runId={runId!} id={e} />
                ))}
              </div>
            </div>
          ))}
        </Card>
      )}
    </section>
  );
}
