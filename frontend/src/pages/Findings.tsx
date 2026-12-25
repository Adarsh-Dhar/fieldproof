import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, type ActionItem, type Finding } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";
import Drawer from "../components/ui/Drawer";
import Badge from "../components/ui/Badge";

const DETERMINISTIC = new Set(["coverage", "timing", "methodology", "integrity"]);

export default function Findings() {
  const { runId, chooseRun, Selectors } = useSelection();
  const { projectId } = useParams();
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
  const [selected, setSelected] = useState<Finding | null>(null);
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
                   className={`finding finding-clickable${isHighlight ? " highlight" : ""}`}
                   role="button" tabIndex={0}
                   aria-label={`Open details for finding ${f.id}`}
                   onClick={() => setSelected(f)}
                   onKeyDown={(e) => {
                     if (e.key === "Enter" || e.key === " ") {
                       e.preventDefault(); setSelected(f);
                     }
                   }}>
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
                  <Link to={reviewLink(runId, f.id, projectId)}
                        onClick={(e) => e.stopPropagation()}>
                    Review this finding</Link>
                </p>
              </div>
            );
          })}
          {!shown.length && <p>No findings.</p>}
        </div>
      )}
      {selected && runId && (
        <FindingDrawer finding={selected}
                       action={actionFor(selected.id)}
                       runId={runId}
                       reviewTo={reviewLink(runId, selected.id, projectId)}
                       onClose={() => setSelected(null)} />
      )}
    </section>
  );
}

function reviewLink(runId: string, findingId: string, projectId?: string) {
  const qs = `run=${encodeURIComponent(runId)}` +
    `&finding=${encodeURIComponent(findingId)}`;
  return projectId
    ? `/projects/${encodeURIComponent(projectId)}/review/queue?${qs}`
    : `/workbench?${qs}`;
}

/** Right-side detail drawer: full finding record without leaving the
 *  findings list. All data comes from the already-loaded run payload. */
function FindingDrawer({ finding: f, action: a, runId, reviewTo, onClose }: {
  finding: Finding; action?: ActionItem; runId: string;
  reviewTo: string; onClose: () => void;
}) {
  const deterministic = DETERMINISTIC.has(f.node);
  return (
    <Drawer open onClose={onClose}
            title={<><code>{f.id}</code> — finding detail</>}>
      <div className="finding-head" style={{ marginBottom: 10 }}>
        <StatusBadge value={f.severity} />{" "}
        <StatusBadge value={f.status} />{" "}
        <Badge tone={deterministic ? "info" : "accent"}>
          {deterministic ? "deterministic check" : "agent-generated"}
        </Badge>
      </div>
      <h3>{f.rule_title || f.rule}</h3>
      <p>{f.message}</p>
      <dl className="meta">
        <dt>Rule</dt><dd><code>{f.rule}</code></dd>
        <dt>Node</dt><dd>{f.node}</dd>
        <dt>Subject</dt><dd>{f.subject}</dd>
        <dt>Severity</dt><dd>{f.severity}</dd>
        <dt>Status</dt><dd>{f.status}</dd>
      </dl>
      {f.evidence?.length > 0 && (
        <>
          <h3>Evidence</h3>
          <div className="evidence">
            {f.evidence.map((e) => (
              <EvidenceReference key={e} runId={runId} id={e} />
            ))}
          </div>
        </>
      )}
      {a && (
        <>
          <h3>Suggested action</h3>
          <dl className="meta">
            <dt>Type</dt><dd>{a.type}</dd>
            <dt>Priority</dt><dd>{a.priority}</dd>
            <dt>Status</dt><dd><StatusBadge value={a.status ?? "proposed"} /></dd>
            <dt>Tracking</dt>
            <dd><StatusBadge value={a.tracking_status ?? "proposed"} /></dd>
            {a.tracking_reviewer &&
              <><dt>Updated by</dt><dd>{a.tracking_reviewer}</dd></>}
            {a.tracking_timestamp &&
              <><dt>Updated</dt><dd>{a.tracking_timestamp}</dd></>}
            {a.tracking_note &&
              <><dt>Note</dt><dd>{a.tracking_note}</dd></>}
            {a.closing_test &&
              <><dt>Closes when</dt><dd>{a.closing_test}</dd></>}
          </dl>
          <p>{a.description}</p>
        </>
      )}
      <p>
        <Link to={reviewTo}>Open in review queue →</Link>
      </p>
    </Drawer>
  );
}
