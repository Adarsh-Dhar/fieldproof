import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Activity, AlertTriangle, Clock3, Download, GitBranch, Wrench,
} from "lucide-react";
import { api, ApiError, type ExecutionEvent, type ExecutionOperation,
         type ExecutionTrace, type RunStatus } from "../api/client";

type Tab = "workflow" | "agents" | "tools" | "events";
type ProblemFilter = "all" | "failures" | "retries" | "incomplete";

const PROBLEM_FILTERS: { id: ProblemFilter; title: string }[] = [
  { id: "all", title: "All" },
  { id: "failures", title: "Failures" },
  { id: "retries", title: "Retries" },
  { id: "incomplete", title: "Incomplete" },
];

const INCOMPLETE_STATUSES = new Set([
  "partial", "skipped", "not_run", "incomplete", "not_applicable",
  "awaiting_approval", "running", "challenged", "disputed", "invalid",
  "cancelled", "cancelling",
]);

function eventMatchesFilter(event: ExecutionEvent, filter: ProblemFilter): boolean {
  if (filter === "all") return true;
  const status = (event.status ?? "").toLowerCase();
  const type = event.event_type;
  if (filter === "failures") {
    return type.includes("failed") || type.includes("failure")
      || !!event.error_code || status === "failed" || status === "invalid_evidence";
  }
  if (filter === "retries") return type.includes("retry");
  return INCOMPLETE_STATUSES.has(status) || type.endsWith("_skipped");
}

function operationMatchesFilter(item: ExecutionOperation, filter: ProblemFilter): boolean {
  if (filter === "all") return true;
  const status = (item.status ?? "").toLowerCase();
  if (filter === "failures") return status === "failed" || !!item.error_code;
  if (filter === "retries") return item.retries > 0;
  return INCOMPLETE_STATUSES.has(status);
}

function formatDuration(value?: number | null): string {
  if (value == null) return "—";
  if (value < 1000) return `${value} ms`;
  return `${(value / 1000).toFixed(2)} s`;
}

function label(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

function stateClass(status?: string | null): string {
  const value = (status ?? "unknown").toLowerCase();
  if (["success", "completed", "accepted", "approve", "ran"].includes(value)) return "success";
  if (["failed", "invalid", "reject", "disputed"].includes(value)) return "danger";
  if (["partial", "retrying", "awaiting_approval", "challenged"].includes(value)) return "warning";
  if (["skipped", "not_applicable", "not_run", "cancelled", "cancelling"].includes(value)) return "muted";
  return "info";
}

function Metric({ label: title, value, icon }: {
  label: string; value: number | string; icon: ReactNode;
}) {
  return (
    <div className="exec-metric">
      <div className="exec-metric-icon">{icon}</div>
      <div className="exec-metric-value">{value}</div>
      <div className="exec-metric-label">{title}</div>
    </div>
  );
}

function OperationList({ items, kind, emptyHint }: {
  items: ExecutionOperation[]; kind: "agent" | "tool" | "stage";
  emptyHint?: string;
}) {
  if (!items.length) return (
    <div className="exec-empty">
      {emptyHint ?? `No ${kind} events have been recorded yet.`}
    </div>
  );
  return (
    <div className="exec-operation-list">
      {items.map((item) => (
        <details className="exec-operation" key={item.operation_id}>
          <summary>
            <span className={`exec-dot ${stateClass(item.status)}`} />
            <span className="exec-operation-name">{label(item.name)}</span>
            <span className={`exec-status ${stateClass(item.status)}`}>{label(item.status)}</span>
            <span className="exec-operation-meta">
              {item.attempts > 0 ? `${item.attempts} attempts · ` : ""}
              {item.retries > 0 ? `${item.retries} retries · ` : ""}
              {formatDuration(item.duration_ms)}
            </span>
          </summary>
          <div className="exec-operation-detail">
            <div><strong>Operation:</strong> <code>{item.operation_id}</code></div>
            {item.parent_operation_id && <div><strong>Parent:</strong> <code>{item.parent_operation_id}</code></div>}
            {item.started_at && <div><strong>Started:</strong> {new Date(item.started_at).toLocaleString()}</div>}
            {item.finished_at && <div><strong>Finished:</strong> {new Date(item.finished_at).toLocaleString()}</div>}
            {item.failures > 0 && <div><strong>Failed attempts:</strong> {item.failures}</div>}
            {item.error_code && <div className="error"><strong>Error category:</strong> {label(item.error_code)}</div>}
            {item.result_shape && <pre>{JSON.stringify(item.result_shape, null, 2)}</pre>}
          </div>
        </details>
      ))}
    </div>
  );
}

function EventRow({ event }: { event: ExecutionEvent }) {
  const detail = event.details ?? {};
  return (
    <article className="exec-event-row">
      <div className="exec-event-marker"><span className={`exec-dot ${stateClass(event.status)}`} /></div>
      <div className="exec-event-body">
        <div className="exec-event-heading">
          <strong>{label(event.event_type)}</strong>
          <span className={`exec-status ${stateClass(event.status)}`}>{event.status ? label(event.status) : label(event.actor_type)}</span>
        </div>
        <div className="exec-event-subtitle">{label(event.actor_type)} · {label(event.actor)}</div>
        <div className="exec-event-meta">
          {new Date(event.timestamp).toLocaleTimeString()} · {" "}
          {event.attempt ? `Attempt ${event.attempt} · ` : ""}
          {formatDuration(event.duration_ms)}
          {event.error_code ? ` · ${label(event.error_code)}` : ""}
        </div>
        {Object.keys(detail).length > 0 && (
          <details className="exec-event-details">
            <summary>Safe event details</summary>
            <pre>{JSON.stringify(detail, null, 2)}</pre>
          </details>
        )}
        {(event.input_sha256 || event.output_sha256) && (
          <details className="exec-event-details">
            <summary>Payload integrity digests</summary>
            {event.input_sha256 && <div>Input SHA-256: <code>{event.input_sha256}</code></div>}
            {event.output_sha256 && <div>Output SHA-256: <code>{event.output_sha256}</code></div>}
          </details>
        )}
      </div>
    </article>
  );
}

export default function AgentExecutionTrace({
  runId, status,
}: { runId: string; status?: RunStatus | null }) {
  const [trace, setTrace] = useState<ExecutionTrace | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("workflow");
  const [filter, setFilter] = useState<ProblemFilter>("all");
  const [refreshing, setRefreshing] = useState(false);

  const terminal = !!status?.finished || !!status?.error || !!status?.awaiting_approval;

  const load = useCallback(async () => {
    if (!runId) return;
    setRefreshing(true);
    try {
      const result = await api.execution(runId);
      setTrace(result);
      setError("");
    } catch (e) {
      // The API run can exist a fraction before ingestion creates the internal
      // run ID. Keep polling rather than showing a permanent failure.
      if (e instanceof ApiError && e.status === 404 && !terminal) {
        setError("Waiting for the workflow to create its internal run record…");
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setRefreshing(false);
    }
  }, [runId, terminal]);

  useEffect(() => {
    void load();
    if (terminal) return;
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [load, terminal]);

  const handoffs = useMemo(
    () => (trace?.events ?? []).filter((event) => event.event_type === "handoff"),
    [trace],
  );

  const visibleAgents = useMemo(
    () => (trace?.agents ?? []).filter((item) => operationMatchesFilter(item, filter)),
    [trace, filter],
  );
  const visibleTools = useMemo(
    () => (trace?.tools ?? []).filter((item) => operationMatchesFilter(item, filter)),
    [trace, filter],
  );
  const visibleStages = useMemo(
    () => (trace?.stages ?? []).filter((item) => operationMatchesFilter(item, filter)),
    [trace, filter],
  );
  const visibleEvents = useMemo(
    () => [...(trace?.events ?? [])].reverse()
      .filter((event) => eventMatchesFilter(event, filter)),
    [trace, filter],
  );

  function downloadTrace() {
    if (!trace) return;
    const blob = new Blob([JSON.stringify(trace, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `fieldproof-execution-${runId}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  }

  if (!runId) return null;
  const summary = trace?.summary;

  return (
    <section className="exec-observatory" aria-label="Agent execution observatory">
      <header className="exec-observatory-header">
        <div>
          <div className="exec-eyebrow"><Activity size={14} /> EXECUTION OBSERVATORY</div>
          <h2>Agent and tool execution</h2>
          <p>Persisted execution events from this audit run. Raw evidence and model prompts are not displayed here.</p>
        </div>
        <div className="exec-header-actions">
          <span className={`exec-mode ${(trace?.mode === "offline" || status?.offline) ? "offline" : "live"}`}>
            {(trace?.mode === "offline" || status?.offline)
              ? "OFFLINE · SCRIPTED" : trace?.mode === "live" ? "LIVE · MODEL" : "MODE PENDING"}
          </span>
          <button type="button" className="exec-button" onClick={() => void load()} disabled={refreshing}>
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button type="button" className="exec-button primary" onClick={downloadTrace} disabled={!trace}>
            <Download size={14} /> Export JSON
          </button>
        </div>
      </header>

      {summary && (
        <div className="exec-metrics-grid">
          <Metric label="Agent operations" value={summary.agent_operations} icon={<Activity size={18} />} />
          <Metric label="Agent attempts" value={summary.agent_attempts} icon={<Clock3 size={18} />} />
          <Metric label="Tool calls" value={summary.tool_calls} icon={<Wrench size={18} />} />
          <Metric label="Retries" value={summary.retries} icon={<GitBranch size={18} />} />
          <Metric label="Failed agents" value={summary.failed_agents} icon={<AlertTriangle size={18} />} />
          <Metric label="Handoffs" value={summary.handoffs} icon={<GitBranch size={18} />} />
        </div>
      )}

      {error && <div className="exec-alert" role="status">{error}</div>}
      {!trace && !error && <div className="exec-empty">Loading execution events…</div>}
      {trace && (
        <>
          {trace.reliability && (
            <section className={`exec-reliability ${trace.reliability.degraded ? "degraded" : "complete"}`}
              aria-label="Run reliability status">
              <div className="exec-reliability-heading">
                <div>
                  <strong>Execution quality: {label(trace.reliability.execution_status)}</strong>
                  <div className="exec-reliability-note">
                    {trace.reliability.degraded
                      ? "This run is partial. Missing AI assessments must not be treated as passed or supported."
                      : ["in_progress", "running"].includes(trace.reliability.execution_status)
                      ? "No terminal degradation is recorded so far; this workflow is still in progress."
                      : "Provider calls completed without a recorded terminal degradation. Human ecological review is still required."}
                  </div>
                </div>
                <span className={`exec-status ${trace.reliability.degraded ? "warning" : "success"}`}>
                  {trace.reliability.degraded
                    ? "DEGRADED"
                    : ["in_progress", "running"].includes(trace.reliability.execution_status)
                    ? "IN PROGRESS"
                    : "NO DEGRADED FAILURES"}
                </span>
              </div>
              <div className="exec-reliability-stats">
                <span>Provider circuit: <strong>{label(trace.reliability.provider_circuit?.state ?? "unknown")}</strong></span>
                <span>Agent failures: <strong>{trace.reliability.agent_failure_count}</strong></span>
                <span>Agent skips: <strong>{trace.reliability.agent_skipped_count ?? 0}</strong></span>
                <span>Tool failures: <strong>{trace.reliability.tool_failure_count ?? 0}</strong></span>
                <span>Stage failures: <strong>{trace.reliability.stage_failure_count ?? 0}</strong></span>
                <span>Retries: <strong>{trace.reliability.agent_retry_count}</strong></span>
                <span>Incomplete stages: <strong>{trace.reliability.incomplete_stage_count}</strong></span>
              </div>
              {trace.reliability.degradation_reasons.length > 0 && (
                <ul className="exec-reliability-reasons">
                  {trace.reliability.degradation_reasons.map((reason) => (
                    <li key={reason}>{label(reason)}</li>
                  ))}
                </ul>
              )}
              {Object.keys(trace.reliability.error_categories ?? {}).length > 0 && (
                <div className="exec-reliability-errors">
                  <strong>Recorded error categories</strong>
                  <div className="exec-reliability-error-list">
                    {Object.entries(trace.reliability.error_categories).map(([code, count]) => (
                      <span key={code}>{label(code)} <b>{count}</b></span>
                    ))}
                  </div>
                </div>
              )}
              {trace.reliability.provider_circuit?.state === "open" && (
                <div className="exec-circuit-warning" role="alert">
                  Provider circuit is open. New model calls are blocked for this audit.
                  Start a new audit after fixing the provider or quota issue.
                </div>
              )}
            </section>
          )}

          <div className="exec-observatory-summary">
            <span><strong>{trace.events.length}</strong> events loaded{trace.truncated ? " (truncated)" : ""}</span>
            <span><strong>{summary?.stage_failures ?? 0}</strong> failed stages</span>
            <span><strong>{summary?.failed_tool_calls ?? 0}</strong> failed tool calls</span>
            <span><strong>{summary?.agent_duration_ms ? formatDuration(summary.agent_duration_ms) : "—"}</strong> agent time</span>
          </div>

          <div className="exec-filters" role="group" aria-label="Problem filters">
            {PROBLEM_FILTERS.map(({ id, title }) => (
              <button key={id} type="button"
                className={`exec-filter-chip ${filter === id ? "active" : ""}`}
                aria-pressed={filter === id}
                onClick={() => setFilter(id)}>
                {title}
              </button>
            ))}
          </div>

          <div className="exec-tabs" role="tablist" aria-label="Execution views">
            {([
              ["workflow", "Workflow"], ["agents", "Agents"],
              ["tools", "Tools"], ["events", "Event timeline"],
            ] as [Tab, string][]).map(([id, title]) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id}
                className={tab === id ? "active" : ""} onClick={() => setTab(id)}>
                {title}
              </button>
            ))}
          </div>

          {tab === "workflow" && (
            <div className="exec-workflow-view">
              <div className="exec-stage-grid">
                {visibleStages.map((stage) => (
                  <div key={stage.operation_id} className="exec-stage-card">
                    <div className="exec-stage-title">{label(stage.name)}</div>
                    <span className={`exec-status ${stateClass(stage.status)}`}>{label(stage.status)}</span>
                    <div className="exec-stage-meta">{formatDuration(stage.duration_ms)}</div>
                  </div>
                ))}
                {!visibleStages.length && <div className="exec-empty">
                  {filter === "all"
                    ? "Stage events will appear as the workflow progresses."
                    : `No stages match the "${label(filter)}" filter.`}
                </div>}
              </div>
              <h3><GitBranch size={16} /> Workflow handoffs</h3>
              <div className="exec-handoff-list">
                {handoffs.map((event) => (
                  <div className="exec-handoff" key={event.event_id}>
                    <span>{event.details?.source_stage ?? event.actor}</span>
                    <span className="exec-handoff-arrow">→</span>
                    <strong>{event.details?.target_stage ?? "Next stage"}</strong>
                  </div>
                ))}
                {!handoffs.length && <div className="exec-empty">Handoffs will appear as stages complete.</div>}
              </div>
            </div>
          )}
          {tab === "agents" && <OperationList items={visibleAgents} kind="agent"
            emptyHint={filter === "all" ? undefined : `No agents match the "${label(filter)}" filter.`} />}
          {tab === "tools" && <OperationList items={visibleTools} kind="tool"
            emptyHint={filter === "all" ? undefined : `No tools match the "${label(filter)}" filter.`} />}
          {tab === "events" && (
            <div className="exec-event-list">
              {visibleEvents.map((event) => <EventRow key={event.event_id} event={event} />)}
              {!visibleEvents.length && <div className="exec-empty">
                {filter === "all"
                  ? "No execution events have been recorded yet."
                  : `No events match the "${label(filter)}" filter.`}
              </div>}
            </div>
          )}
          <footer className="exec-observatory-footer">
            <span>Run <code>{trace.run_id}</code></span>
            <span>Generated {new Date(trace.generated_at).toLocaleTimeString()}</span>
            <span>Events are append-only</span>
          </footer>
        </>
      )}
    </section>
  );
}
