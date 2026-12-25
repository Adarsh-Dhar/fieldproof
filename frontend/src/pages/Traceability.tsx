import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type TraceData, type TraceNode } from "../api/client";
import {
  KIND_LABELS, NODE_KINDS, REL_LABELS, danglingFor, filterNodes,
  linksFor, nodeBadge, nodeIndex, provenanceOf,
  type LinkView,
} from "../api/traceUtils";
import { useSelection } from "../api/selection";
import EvidenceReference from "../components/EvidenceReference";
import StatusBadge from "../components/StatusBadge";
import TraceGraph from "../components/TraceGraph";

function NodeBadge({ node }: { node: TraceNode }) {
  const b = nodeBadge(node);
  return b ? <StatusBadge value={b} /> : null;
}

function SummaryTable({ summary }: { summary: Record<string, any> }) {
  const skip = new Set(["kind", "source_id", "generated_id", "duplicate_id"]);
  const entries = Object.entries(summary ?? {})
    .filter(([k, v]) => !skip.has(k) && v !== "" && v != null);
  if (!entries.length) return null;
  return (
    <table className="map-props">
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k}>
            <td className="map-prop-key">{k}</td>
            <td>{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function LinkRow({ other, rel, direction, onSelect, resolved }: {
  other: string; rel: string; direction: "out" | "in";
  onSelect: (id: string) => void; resolved: boolean;
}) {
  const text = REL_LABELS[rel] ?? rel;
  return (
    <button className="link trace-link" onClick={() => resolved && onSelect(other)}>
      {direction === "out"
        ? <>{text} → <strong>{other}</strong></>
        : <><strong>{other}</strong> — {text} →</>}
      {!resolved && <span className="error"> (unresolved)</span>}
    </button>
  );
}

function NodeDetail({ node, trace, onSelect }: {
  node: TraceNode; trace: TraceData; onSelect: (id: string) => void;
}) {
  const idx = useMemo(() => nodeIndex(trace), [trace]);
  const { out, into } = useMemo(
    () => linksFor(node.id, trace.links), [node.id, trace.links]);
  const dangles = useMemo(
    () => danglingFor(node.id, trace.dangling), [node.id, trace.dangling]);
  const prov = provenanceOf(node);
  const kindLabel = KIND_LABELS[node.kind] ?? node.kind;

  const linkGroup = (views: LinkView[], direction: "out" | "in") => (
    <div className="trace-links">
      {views.map(({ link, other }, i) => (
        <div key={i} className="trace-link-row">
          <span className="rule">{REL_LABELS[link.rel] ?? link.rel}</span>
          <LinkRow other={other} rel={link.rel} direction={direction}
                   onSelect={onSelect} resolved={idx.has(other)} />
          {idx.has(other) && (
            <span className="hint"> {idx.get(other)!.kind}</span>
          )}
        </div>
      ))}
    </div>
  );

  return (
    <div className="trace-detail">
      <div className="finding-head">
        <span className="badge">{kindLabel}</span>
        <code>{node.id}</code> <NodeBadge node={node} />
      </div>
      <h2 className="trace-title">{node.label}</h2>

      {node.kind === "claim" && (
        <>
          <blockquote>{node.quote}</blockquote>
          <dl className="meta">
            <dt>Page</dt><dd>{node.page ?? "—"}</dd>
            <dt>Locator</dt><dd>{node.source_locator ?? "—"}</dd>
            <dt>Type</dt><dd>{node.type ?? "—"}</dd>
            {node.species_group && <><dt>Group</dt><dd>{node.species_group}</dd></>}
            <dt>Verdict</dt><dd><StatusBadge value={node.verdict} /></dd>
          </dl>
          {node.reasoning && <p className="reasoning">{node.reasoning}</p>}
          {!!node.missing?.length && (
            <div>
              <h3>Missing evidence</h3>
              <ul className="plain">{node.missing.map((m: string, i: number) =>
                <li key={i} className="hint">{m}</li>)}</ul>
            </div>
          )}
          {node.safer_wording && (
            <p className="safer">Safer wording: {node.safer_wording}</p>
          )}
        </>
      )}

      {node.kind === "finding" && (
        <>
          <p>{node.message}</p>
          <dl className="meta">
            <dt>Rule</dt><dd><code>{node.rule}</code></dd>
            <dt>Severity</dt><dd><StatusBadge value={node.severity} /></dd>
            <dt>Status</dt><dd><StatusBadge value={node.status} /></dd>
            <dt>Subject</dt><dd>{node.subject ?? "—"}</dd>
            <dt>Node</dt><dd>{node.node ?? "—"}</dd>
          </dl>
          <p><Link to="/findings">Open findings for this run</Link></p>
        </>
      )}

      {node.kind === "file" && (
        <dl className="meta">
          <dt>SHA-256</dt><dd><code className="sha">{node.sha256 || "—"}</code></dd>
          <dt>Bytes</dt><dd>{node.bytes_ ?? "—"}</dd>
        </dl>
      )}

      {(node.kind === "observation" || node.kind === "survey"
        || node.kind === "weather") && (
        <>
          <SummaryTable summary={node.summary} />
          {node.kind === "observation" && node.summary?.evidence_reference && (
            <p className="hint">Evidence ref:{" "}
              <EvidenceReference runId={trace.run_id}
                id={node.summary.evidence_reference} /></p>
          )}
        </>
      )}

      {node.kind === "page" && (
        <>
          <dl className="meta">
            <dt>Page</dt><dd>{node.page ?? "—"}</dd>
            <dt>Doc kind</dt><dd>{node.doc_kind ?? "—"}</dd>
            <dt>Source</dt><dd>{node.source_file ?? "—"}</dd>
            {node.unreadable && <><dt>Warning</dt>
              <dd className="error">page text could not be extracted</dd></>}
          </dl>
          <EvidenceReference runId={trace.run_id} id={node.id} />
        </>
      )}

      {(node.kind === "geo" || node.kind === "geo_feature") && (
        <>
          <dl className="meta">
            <dt>Layer</dt><dd>{node.layer ?? "—"}</dd>
            {node.index != null && <><dt>Index</dt><dd>{node.index}</dd></>}
            {node.feature_count != null &&
              <><dt>Features</dt><dd>{node.feature_count}</dd></>}
            {node.source_file && <><dt>Source</dt><dd>{node.source_file}</dd></>}
          </dl>
          {node.kind === "geo_feature" && node.properties && (
            <SummaryTable summary={node.properties} />
          )}
        </>
      )}

      {node.kind === "human_review_event" && (
        <>
          <dl className="meta">
            <dt>Decision</dt><dd><StatusBadge value={node.decision} /></dd>
            <dt>Reviewer</dt><dd>{node.reviewer ?? "—"}</dd>
            <dt>Declared role</dt>
            <dd>{node.declared_role || "not declared (self-declared roles are not verified)"}</dd>
            <dt>Finding</dt><dd><code>{node.finding_id ?? "—"}</code></dd>
            <dt>Timestamp</dt><dd>{node.timestamp ?? "—"}</dd>
            {!!node.evidence_ids?.length &&
              <><dt>Cites</dt><dd>{node.evidence_ids.join(", ")}</dd></>}
          </dl>
          {node.rationale && <p className="reasoning">{node.rationale}</p>}
          <p className="hint">Human finding review — separate from the AI
            adversarial review records.</p>
        </>
      )}

      {node.kind === "evidence_request" && (
        <>
          <dl className="meta">
            <dt>Type</dt><dd>{String(node.request_type ?? "").replace(/_/g, " ")}</dd>
            <dt>Status</dt><dd><StatusBadge value={node.status} /></dd>
            <dt>Finding</dt><dd><code>{node.finding_id ?? "—"}</code></dd>
            <dt>Requested by</dt><dd>{node.reviewer ?? "—"}</dd>
            <dt>From</dt><dd>{node.requested_from || "—"}</dd>
            <dt>Due</dt><dd>{node.due_date || "—"}</dd>
            <dt>Created</dt><dd>{node.created_at ?? "—"}</dd>
            {node.status === "fulfilled" && <>
              <dt>Fulfilled by</dt><dd>{node.fulfilled_by ?? "—"}</dd>
              <dt>Submission run</dt>
              <dd><code>{node.submission_run_id ?? "—"}</code></dd>
              <dt>Fulfilled at</dt><dd>{node.fulfilled_at ?? "—"}</dd>
            </>}
          </dl>
          <p>{node.description}</p>
        </>
      )}

      {node.kind === "evidence_request_event" && (
        <dl className="meta">
          <dt>Event</dt><dd>{node.event ?? "—"}</dd>
          <dt>Request</dt><dd><code>{node.request_id ?? "—"}</code></dd>
          <dt>Reviewer</dt><dd>{node.reviewer ?? "—"}</dd>
          <dt>Submission run</dt>
          <dd><code>{node.submission_run_id ?? "—"}</code></dd>
          <dt>Timestamp</dt><dd>{node.timestamp ?? "—"}</dd>
          {!!node.evidence_ids?.length &&
            <><dt>Evidence</dt><dd>{node.evidence_ids.join(", ")}</dd></>}
          {node.note && <><dt>Note</dt><dd>{node.note}</dd></>}
        </dl>
      )}

      {node.kind === "external_evidence_reference" && (
        <dl className="meta">
          <dt>Evidence</dt><dd><code>{node.evidence_id ?? "—"}</code></dd>
          <dt>Source run</dt>
          <dd><code>{node.source_run ?? "—"}</code></dd>
          <dt>Verified</dt>
          <dd>{node.verified ? "yes — resolves in submission run"
                              : "no — not found in submission run"}</dd>
          <dt>Source file</dt><dd>{node.source_file || "—"}</dd>
          <dt>SHA-256</dt>
          <dd><code className="sha">{node.file_sha256 || "—"}</code></dd>
          <dt>Submitted at</dt><dd>{node.submitted_at || "—"}</dd>
        </dl>
      )}

      {(node.kind === "action" || node.kind === "review"
        || node.kind === "challenge") && (
        <dl className="meta">
          {node.type && <><dt>Type</dt><dd>{node.type}</dd></>}
          {node.priority && <><dt>Priority</dt><dd>{node.priority}</dd></>}
          {node.status && <><dt>Status</dt><dd>{node.status}</dd></>}
          {node.round != null && <><dt>Round</dt><dd>{node.round}</dd></>}
          {node.result && <><dt>Result</dt><dd>{node.result}</dd></>}
          {node.challenge_reason &&
            <><dt>Reason</dt><dd>{node.challenge_reason}</dd></>}
          {node.closing_test &&
            <><dt>Closes when</dt><dd>{node.closing_test}</dd></>}
          {!!node.evidence_ids?.length &&
            <><dt>Cites</dt><dd>{node.evidence_ids.join(", ")}</dd></>}
        </dl>
      )}

      {prov && (
        <>
          <h3>Source provenance</h3>
          <dl className="meta">
            <dt>File</dt><dd>{prov.file ?? "—"}</dd>
            <dt>Row</dt><dd>{prov.row ?? "—"}</dd>
            <dt>SHA-256</dt>
            <dd><code className="sha">{prov.sha ?? "—"}</code></dd>
            {prov.hashVerified != null && (
              <><dt>Hash check</dt>
              <dd className={prov.hashVerified ? "ok" : "error"}>
                {prov.hashVerified ? "matches manifest" : "MISMATCH"}</dd></>)}
          </dl>
        </>
      )}

      <h3>Trace links</h3>
      {!!out.length && <>
        <h3 className="trace-sub">This record points to</h3>
        {linkGroup(out, "out")}
      </>}
      {!!into.length && <>
        <h3 className="trace-sub">Referenced by</h3>
        {linkGroup(into, "in")}
      </>}
      {!out.length && !into.length && (
        <p className="hint">No trace links for this record.</p>
      )}

      {!!dangles.length && (
        <>
          <h3 className="trace-sub">Unresolved references</h3>
          <ul className="plain">
            {dangles.map((d, i) => (
              <li key={i} className="error">
                {d.from} → {d.ref} ({REL_LABELS[d.rel] ?? d.rel})
                {d.reason ? ` — ${d.reason}` : ""}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export default function Traceability() {
  const { project, runId, Selectors } = useSelection();
  const [trace, setTrace] = useState<TraceData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [view, setView] = useState<"list" | "graph">("list");

  useEffect(() => {
    setTrace(null); setSelectedId(""); setError(""); setQuery(""); setKind("");
    if (!runId) return;
    setLoading(true);
    api.trace(runId)
      .then(setTrace)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [runId]);

  const nodes = useMemo(
    () => filterNodes(trace, query, kind), [trace, query, kind]);
  const idx = useMemo(() => nodeIndex(trace), [trace]);
  const selected = selectedId ? idx.get(selectedId) : null;

  const kindCounts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const n of trace?.nodes ?? []) c[n.kind] = (c[n.kind] ?? 0) + 1;
    return c;
  }, [trace]);

  return (
    <section className="trace-page">
      <h1>Evidence Traceability</h1>
      <Selectors />
      {!runId && <p>Select an audit run.</p>}
      {loading && <p><span className="spinner" />Loading trace graph…</p>}
      {error && <p className="error">Could not load trace data: {error}</p>}

      {runId && trace && !loading && (
        <>
          <div className="card trace-summary">
            <strong>{trace.project || "run"}</strong>
            {" · run "}<code>{trace.run_id}</code>
            <span className="hint">
              {" · "}{trace.stats?.nodes ?? trace.nodes.length} records ·{" "}
              {trace.stats?.links ?? trace.links.length} links
              {trace.stats?.dangling ? (
                <span className="error">
                  {" · "}{trace.stats.dangling} unresolved reference
                  {trace.stats.dangling > 1 ? "s" : ""}
                </span>
              ) : " · all citations resolve"}
            </span>
            {trace.manifest_sha256 && (
              <span className="hint">
                {" · manifest "}<code>{String(trace.manifest_sha256).slice(0, 12)}…</code>
              </span>
            )}
          </div>

          <div className="row" role="group" aria-label="Trace view">
            <button type="button"
                    className={view === "list" ? "" : "link"}
                    onClick={() => setView("list")}>
              List explorer
            </button>
            <button type="button"
                    className={view === "graph" ? "" : "link"}
                    onClick={() => setView("graph")}>
              Graph view
            </button>
          </div>

          {view === "graph" ? (
            <>
              <TraceGraph trace={trace} selectedId={selectedId}
                          setSelectedId={setSelectedId} />
              {selected && (
                <div className="card">
                  <NodeDetail node={selected} trace={trace}
                              onSelect={setSelectedId} />
                </div>
              )}
            </>
          ) : (
          <div className="trace-layout">
            {/* Left: node browser */}
            <aside className="trace-side">
              <div className="card">
                <input
                  type="search" placeholder="Search records…"
                  value={query} onChange={(e) => setQuery(e.target.value)}
                />
                <label>Kind
                  <select value={kind} onChange={(e) => setKind(e.target.value)}>
                    <option value="">all ({trace.nodes.length})</option>
                    {NODE_KINDS.filter((k) => kindCounts[k]).map((k) => (
                      <option key={k} value={k}>
                        {KIND_LABELS[k]} ({kindCounts[k]})
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="card trace-list">
                {nodes.map((n) => (
                  <button key={n.id}
                    className={`trace-item${n.id === selectedId ? " active" : ""}`}
                    onClick={() => setSelectedId(n.id)}>
                    <span className="trace-item-kind">{n.kind}</span>
                    <span className="trace-item-label">{n.label}</span>
                    <NodeBadge node={n} />
                  </button>
                ))}
                {!nodes.length && <p className="hint">No records match.</p>}
              </div>
            </aside>

            {/* Centre: detail */}
            <div className="trace-center">
              {selected ? (
                <div className="card">
                  <NodeDetail node={selected} trace={trace}
                              onSelect={setSelectedId} />
                </div>
              ) : (
                <div className="card">
                  <h2>Trace explorer</h2>
                  <p className="hint">
                    Every claim, finding and record in this audit is a node in
                    the traceability graph. Select one to see exactly which
                    source file, row and SHA-256 it came from — and every
                    other artefact that cites it.
                  </p>
                  <p className="hint">
                    Broken citations (records pointing at evidence that was
                    never submitted) are highlighted in red.
                  </p>
                </div>
              )}
            </div>

            {/* Right: unresolved references + stats */}
            <aside className="trace-side">
              {!!trace.dangling?.length && (
                <div className="card">
                  <h2>Unresolved references</h2>
                  <p className="hint">
                    Citations that point at records not present in this audit
                    snapshot — potential evidence gaps.
                  </p>
                  <ul className="plain">
                    {trace.dangling.map((d, i) => (
                      <li key={i}>
                        <button className="link"
                          onClick={() => setSelectedId(d.from)}>
                          {d.from}
                        </button>
                        <span className="error"> → {d.ref}</span>
                        <div className="hint">
                          {REL_LABELS[d.rel] ?? d.rel}
                          {d.reason ? ` — ${d.reason}` : ""}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="card">
                <h2>Snapshot</h2>
                <dl className="meta">
                  {Object.entries(trace.stats ?? {}).map(([k, v]) => (
                    <div key={k} style={{ display: "contents" }}>
                      <dt>{k.replace(/_/g, " ")}</dt><dd>{v}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </aside>
          </div>
          )}
        </>
      )}
    </section>
  );
}
