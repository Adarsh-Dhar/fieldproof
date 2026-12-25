import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type ActionItem, type Finding } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";

const DETERMINISTIC = new Set(["coverage", "timing", "methodology", "integrity"]);

export default function Findings() {
  const { runId, chooseRun, Selectors } = useSelection();
  const [searchParams, setSearchParams] = useSearchParams();
  const wantedRun = searchParams.get("run") ?? "";
  const wantedFinding = searchParams.get("finding") ?? "";
  const wantedSeverity = searchParams.get("severity") ?? "";
  const wantedTracking = searchParams.get("tracking") ?? "";
  const [findings, setFindings] = useState<Finding[]>([]);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [filter, setFilter] = useState("all");
  const [severity, setSeverity] = useState("");
  const [err, setErr] = useState("");
  const [highlight, setHighlight] = useState("");
  const runParamApplied = useRef("");
  const findingParamApplied = useRef("");

  // Deep link from the comparison explorer: ?run=<api run>&finding=<id>
  // selects that exact audit run, then highlights and scrolls to the finding.
  useEffect(() => {
    if (wantedRun && runParamApplied.current !== wantedRun) {
      runParamApplied.current = wantedRun;
      chooseRun(wantedRun);
    }
  }, [wantedRun, chooseRun]);

  // Deep link from the dashboard severity overview: ?severity=critical
  // pre-selects the corresponding severity filter.
  useEffect(() => {
    if (wantedSeverity) setSeverity(wantedSeverity);
  }, [wantedSeverity]);

  useEffect(() => {
    setFindings([]); setActions([]); setErr(""); setHighlight("");
    if (runId) {
      api.findings(runId).then(setFindings)
        .catch((e) => setErr(`Could not load findings: ${e.message}`));
      api.actions(runId).then(setActions)
        .catch((e) => setErr(`Could not load actions: ${e.message}`));
    }
  }, [runId]);

  useEffect(() => {
    if (!wantedFinding || !findings.length) return;
    if (findingParamApplied.current === `${runId}:${wantedFinding}`) return;
    const el = document.getElementById(`finding-${wantedFinding}`);
    if (!el) return;
    findingParamApplied.current = `${runId}:${wantedFinding}`;
    setHighlight(wantedFinding);
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 2400);
  }, [findings, wantedFinding, runId]);

  const actionFor = (fid: string) => actions.find((a) => a.finding_id === fid);
  const shown = findings.filter((f) => {
    if (severity && f.severity !== severity) return false;
    if (wantedTracking) {
      const t = actionFor(f.id)?.tracking_status ?? "proposed";
      if (t !== wantedTracking) return false;
    }
    return filter === "all" ? true
      : filter === "deterministic" ? DETERMINISTIC.has(f.node)
      : !DETERMINISTIC.has(f.node);
  });
  const severities = [...new Set(findings.map((f) => f.severity))]
    .sort();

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
            <label>Severity
              <select value={severity}
                      onChange={(e) => setSeverity(e.target.value)}>
                <option value="">all severities</option>
                {severities.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </label>
          </div>
          <p className="hint">
            Deterministic findings come from code checks and cannot be changed
            by any model. Agent findings/explanations are model output.
          </p>
          {(wantedSeverity || wantedTracking) && (
            <p className="hint">
              Active filters:{" "}
              {wantedSeverity && <>severity <code>{wantedSeverity}</code>{" "}</>}
              {wantedTracking && <>remediation tracking{" "}
                <code>{wantedTracking.replace(/_/g, " ")}</code></>}
              {" "}
              <button type="button" className="link"
                onClick={() => {
                  const next = new URLSearchParams(searchParams);
                  next.delete("severity");
                  next.delete("tracking");
                  setSearchParams(next);
                }}>Clear filter</button>
            </p>
          )}
          {shown.map((f) => {
            const a = actionFor(f.id);
            const isHighlight = highlight === f.id;
            return (
              <div key={f.id} id={`finding-${f.id}`}
                   className={`finding${isHighlight ? " highlight" : ""}`}>
                <div className="finding-head">
                  <code>{f.id}</code> <StatusBadge value={f.severity} />{" "}
                  <StatusBadge value={f.status} />{" "}
                  <span className="rule">{f.rule_title || f.rule}</span>{" "}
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
                    {" · tracking "}
                    <StatusBadge
                      value={a.tracking_status ?? "proposed"} />
                    {a.tracking_reviewer
                      ? ` by ${a.tracking_reviewer}` : ""}
                    {a.closing_test ? ` · closes when: ${a.closing_test}` : ""}
                  </p>
                )}
                <p className="hint">
                  <Link to={`/workbench?run=${encodeURIComponent(runId)}&finding=${encodeURIComponent(f.id)}`}>
                    Review this finding</Link>
                </p>
              </div>
            );
          })}
          {!shown.length && <p>No findings.</p>}
        </div>
      )}
    </section>
  );
}
