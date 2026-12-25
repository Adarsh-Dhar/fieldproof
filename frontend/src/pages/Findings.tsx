import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, type ActionItem, type Finding, type FindingDiff,
         type ReviewWorkbenchData } from "../api/client";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";
import Drawer from "../components/ui/Drawer";
import Badge from "../components/ui/Badge";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";

const DETERMINISTIC = new Set(["coverage", "timing", "methodology", "integrity"]);

/** Review-workbench payloads cached per run so reopening the drawer (or
 *  another finding in the same run) does not refetch. */
const workbenchCache = new Map<string, ReviewWorkbenchData>();

export default function Findings() {
  const { runId, Selectors } = useSelection();
  const { projectId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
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
  const findingParamApplied = useRef("");

  // The active run is owned by ProjectLayout (?run= → shared context);
  // this page only consumes it. ?severity= deep links pre-select the
  // severity filter and follow the param when it is cleared.
  useEffect(() => {
    setSeverity(wantedSeverity);
  }, [wantedSeverity]);

  useEffect(() => {
    setFindings([]); setActions([]); setErr(""); setHighlight("");
    setFilter("all"); setSelected(null);
    // Run-scoped filters must not leak into the newly selected run; a
    // surviving ?severity= param is re-applied by the effect above.
    setSeverity(wantedSeverity);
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
      <PageHeader title="Findings" />
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {runId && (
        <Card title="Findings">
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
        </Card>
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
  const [wb, setWb] = useState<ReviewWorkbenchData | null>(
    () => workbenchCache.get(runId) ?? null);
  const [wbErr, setWbErr] = useState("");

  // Human review history, evidence requests and re-audit outcomes all
  // live in the review-workbench payload — load it once per run.
  useEffect(() => {
    const cached = workbenchCache.get(runId);
    if (cached) { setWb(cached); setWbErr(""); return; }
    let live = true;
    setWb(null); setWbErr("");
    api.reviewWorkbench(runId)
      .then((d) => { workbenchCache.set(runId, d); if (live) setWb(d); })
      .catch((e) => { if (live) setWbErr(e?.message ?? String(e)); });
    return () => { live = false; };
  }, [runId]);

  const events = (wb?.review_events ?? [])
    .filter((ev) => ev.finding_id === f.id);
  const latest = wb?.latest_reviews?.[f.id];
  const requests = (wb?.evidence_requests ?? [])
    .filter((r) => r.finding_id === f.id);
  const diff = ((wb?.comparison as any)?.finding_diffs as
                FindingDiff[] | undefined)?.find((d) => d.finding_id === f.id);
  const disposition = (wb?.dispositions as any)?.[f.id];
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
      <h3>Human review</h3>
      {wbErr && <p className="hint">Review history unavailable: {wbErr}</p>}
      {!wb && !wbErr && <p className="hint">Loading review history…</p>}
      {wb && !events.length && !latest && (
        <p className="hint">No human review decisions recorded for this
          finding yet.</p>)}
      {latest && (
        <div className="finding">
          <div className="finding-head">
            <StatusBadge value={latest.decision} />{" "}
            <span className="node">
              {latest.reviewer}
              {latest.declared_role ? ` (${latest.declared_role})` : ""}
              {" · "}{latest.timestamp}
            </span>
          </div>
          {latest.rationale && <p>{latest.rationale}</p>}
          {!!latest.evidence_ids?.length && (
            <div className="evidence">
              {latest.evidence_ids.map((e) => (
                <EvidenceReference key={e} runId={runId} id={e} />
              ))}
            </div>
          )}
        </div>
      )}
      {[...events].reverse().slice(latest ? 1 : 0).map((ev) => (
        <div key={ev.event_id} className="finding">
          <div className="finding-head">
            <StatusBadge value={ev.decision} />{" "}
            <span className="node">
              {ev.reviewer}{ev.declared_role ? ` (${ev.declared_role})` : ""}
              {" · "}{ev.timestamp}
            </span>
          </div>
          {ev.rationale && <p>{ev.rationale}</p>}
        </div>
      ))}
      {disposition != null && (
        <p className="hint">Recorded disposition:{" "}
          <code>{JSON.stringify(disposition)}</code></p>)}
      <h3>Evidence requests</h3>
      {wb && !requests.length && (
        <p className="hint">No evidence requests for this finding.</p>)}
      {requests.map((r) => (
        <div key={r.id} className="finding">
          <div className="finding-head">
            <StatusBadge value={r.status} />{" "}
            <span className="node">
              {r.request_type?.replace(/_/g, " ")}{" · "}
              {r.created_at}
            </span>
          </div>
          <p>{r.description}</p>
          {r.fulfilled_at && (
            <p className="hint">Fulfilled {r.fulfilled_at}
              {r.fulfilled_by ? ` by ${r.fulfilled_by}` : ""}</p>)}
        </div>
      ))}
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
      {diff && (
        <>
          <h3>Re-audit result</h3>
          <dl className="meta">
            <dt>Outcome</dt><dd><StatusBadge value={diff.outcome} /></dd>
            {diff.closing_test_result &&
              <><dt>Closing test</dt>
                <dd>{diff.closing_test_result}</dd></>}
            {diff.reason && <><dt>Basis</dt><dd>{diff.reason}</dd></>}
          </dl>
        </>
      )}
      <p>
        <Link to={reviewTo}>Open in review queue →</Link>
      </p>
    </Drawer>
  );
}
