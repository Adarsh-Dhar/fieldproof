import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type ClaimVerdictPair, type Challenges } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";

export default function ClaimReview() {
  const { runId, Selectors } = useSelection();
  const [pairs, setPairs] = useState<ClaimVerdictPair[]>([]);
  const [ch, setCh] = useState<Challenges | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    setPairs([]); setCh(null); setErr("");
    if (runId) {
      api.claims(runId).then(setPairs)
        .catch((e) => setErr(`Could not load claims: ${e.message}`));
      api.challenges(runId).then(setCh)
        .catch((e) => setErr(`Could not load review data: ${e.message}`));
    }
  }, [runId]);

  return (
    <section>
      <h1>Claim review</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && (
        <div className="card">
          {err && <p className="error">{err}</p>}
          {pairs.map(({ claim: c, verdict: v }) => (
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
            </div>
          ))}
          {!pairs.length && <p>No claims extracted — the audit is incomplete, not a pass.</p>}
        </div>
      )}
      {ch && (ch.challenges.length > 0 || Object.keys(ch.review_status).length > 0) && (
        <div className="card">
          <h2>Adversarial review</h2>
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
        </div>
      )}
    </section>
  );
}
