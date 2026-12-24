import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api, type ActionOutcome, type CompareData, type RunComparison,
} from "../api/client";
import { useSelection } from "../api/selection";
import StatusBadge from "../components/StatusBadge";

function MessageList({ title, items, cls }: {
  title: string; items: string[]; cls?: string;
}) {
  if (!items?.length) return null;
  return (
    <div className="card">
      <h2>{title} <span className="hint">({items.length})</span></h2>
      <ul className="plain">
        {items.map((m, i) => <li key={i} className={cls}>{m}</li>)}
      </ul>
    </div>
  );
}

function OutcomeTable({ outcomes }: { outcomes: ActionOutcome[] }) {
  if (!outcomes?.length) return null;
  return (
    <div className="card">
      <h2>Per-finding outcomes <span className="hint">({outcomes.length})</span></h2>
      <table>
        <thead>
          <tr><th>Finding</th><th>Outcome</th><th>Closing test</th>
              <th>Action</th></tr>
        </thead>
        <tbody>
          {outcomes.map((o) => (
            <tr key={o.finding_id}>
              <td>
                <Link to="/findings"><code>{o.finding_id}</code></Link>
                <div className="hint">{o.message}</div>
              </td>
              <td>
                <StatusBadge value={o.result === "still_open" ? "failed"
                  : o.result === "resolved" ? "passed"
                  : o.result === "unverified" ? "unknown" : "review_required"} />
                {o.closing_test_result && (
                  <div className="hint">closing test: {o.closing_test_result}</div>
                )}
                {!!o.changed_evidence?.length && (
                  <div className="error">
                    changed evidence: {o.changed_evidence.join(", ")}
                  </div>
                )}
              </td>
              <td className="hint">{o.closing_test || "—"}</td>
              <td>{o.action_type || "—"}{o.action_status
                ? ` · ${o.action_status}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Compare() {
  const { runId, Selectors } = useSelection();
  const [data, setData] = useState<CompareData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null); setError("");
    if (!runId) return;
    setLoading(true);
    api.compare(runId)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [runId]);

  const cmp = (data?.has_comparison ? data.comparison : null) as
    RunComparison | null;

  return (
    <section>
      <h1>Run comparison</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {loading && <p><span className="spinner" />Comparing runs…</p>}
      {error && <p className="error">Could not load comparison: {error}</p>}

      {runId && data && !loading && !data.has_comparison && (
        <div className="card">
          <p>This is the first decided audit for the project — there is no
            previous approved run to compare against.</p>
          <p className="hint">Run a re-audit after correcting evidence to
            produce a comparison.</p>
        </div>
      )}

      {data && cmp && (
        <>
          <div className="card compare-summary">
            <strong>{data.project}</strong>
            {" · current run "}<code>{data.run_id}</code>
            {" vs previous "}<code>{cmp.previous_run}</code>
            <span className="hint"> (decision: {cmp.previous_decision})</span>
            <div className="map-counts">
              <span className="ok"><strong>{cmp.resolved.length}</strong> resolved</span>
              <span><strong>{cmp.still_open.length}</strong> still open</span>
              <span className="error"><strong>{cmp.new.length}</strong> new</span>
              <span className="error"><strong>{cmp.requires_review.length}</strong> need review</span>
              <span><strong>{cmp.unverified.length}</strong> unverified</span>
              <span><strong>{cmp.disputed.length}</strong> disputed</span>
              <span><strong>{cmp.changed_files.length}</strong> files changed</span>
            </div>
          </div>

          <MessageList title="Resolved findings" cls="ok"
                       items={cmp.resolved} />
          <MessageList title="Findings requiring review"
                       items={cmp.requires_review} />
          <MessageList title="Unverified findings (check did not run)"
                       items={cmp.unverified} />
          <MessageList title="New findings in this run" cls="error"
                       items={cmp.new} />
          <MessageList title="Still open" items={cmp.still_open} />

          {!!cmp.verdict_changes?.length && (
            <div className="card">
              <h2>Verdict changes ({cmp.verdict_changes.length})</h2>
              <table>
                <thead><tr><th>Claim</th><th>Was</th><th>Now</th></tr></thead>
                <tbody>
                  {cmp.verdict_changes.map((v) => (
                    <tr key={v.claim}>
                      <td><code>{v.claim}</code></td>
                      <td><StatusBadge value={v.was} /></td>
                      <td><StatusBadge value={v.now} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {!!cmp.changed_files?.length && (
            <div className="card">
              <h2>Changed evidence files ({cmp.changed_files.length})</h2>
              <p className="hint">These files differ between the two audit
                snapshots — findings touching them cannot auto-resolve.</p>
              <ul className="plain">
                {cmp.changed_files.map((f) => (
                  <li key={f}><code>{f}</code></li>
                ))}
              </ul>
            </div>
          )}

          {!!cmp.disputed?.length && (
            <div className="card">
              <h2>Disputed claims ({cmp.disputed.length})</h2>
              <p className="hint">Claims the reviewer challenged or that
                require human review.</p>
              <ul className="plain">
                {cmp.disputed.map((c) => (
                  <li key={c}><code>{c}</code></li>
                ))}
              </ul>
            </div>
          )}

          <OutcomeTable outcomes={cmp.action_outcomes ?? []} />
        </>
      )}

    </section>
  );
}
