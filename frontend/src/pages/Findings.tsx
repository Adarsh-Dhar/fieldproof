import { useEffect, useState } from "react";
import { api, type ActionItem, type Finding } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";

const DETERMINISTIC = new Set(["coverage", "timing", "methodology", "integrity"]);

export default function Findings() {
  const { runId, Selectors } = useSelection();
  const [findings, setFindings] = useState<Finding[]>([]);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [filter, setFilter] = useState("all");
  const [err, setErr] = useState("");

  useEffect(() => {
    setFindings([]); setActions([]); setErr("");
    if (runId) {
      api.findings(runId).then(setFindings)
        .catch((e) => setErr(`Could not load findings: ${e.message}`));
      api.actions(runId).then(setActions)
        .catch((e) => setErr(`Could not load actions: ${e.message}`));
    }
  }, [runId]);

  const actionFor = (fid: string) => actions.find((a) => a.finding_id === fid);
  const shown = findings.filter((f) =>
    filter === "all" ? true
    : filter === "deterministic" ? DETERMINISTIC.has(f.node)
    : !DETERMINISTIC.has(f.node));

  return (
    <section>
      <h1>Findings</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && (
        <div className="card">
          {err && <p className="error">{err}</p>}
          <div className="row">
            <label>Show
              <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="all">all ({findings.length})</option>
                <option value="deterministic">deterministic checks</option>
                <option value="agent">agent-generated</option>
              </select>
            </label>
          </div>
          <p className="hint">
            Deterministic findings come from code checks and cannot be changed
            by any model. Agent findings/explanations are model output.
          </p>
          {shown.map((f) => {
            const a = actionFor(f.id);
            return (
              <div key={f.id} className="finding">
                <div className="finding-head">
                  <code>{f.id}</code> <StatusBadge value={f.severity} />{" "}
                  <StatusBadge value={f.status} />{" "}
                  <span className="rule">{f.rule}</span>{" "}
                  <span className="node">{f.node} · {f.subject}</span>
                </div>
                <p>{f.message}</p>
                {f.evidence?.length > 0 && (
                  <div className="evidence">
                    {f.evidence.map((e) => (
                      <EvidenceReference key={e} runId={runId} id={e} />
                    ))}
                  </div>
                )}
                {a && (
                  <p className="action">
                    → {a.type} <StatusBadge value={a.status ?? "proposed"} />
                    {a.closing_test ? ` · closes when: ${a.closing_test}` : ""}
                  </p>
                )}
              </div>
            );
          })}
          {!shown.length && <p>No findings.</p>}
        </div>
      )}
    </section>
  );
}
