import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type ActionItem } from "../api/client";
import { useSelection } from "../api/selection";
import RemediationProgressForm from "../components/review/RemediationProgressForm";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import StatusBadge from "../components/StatusBadge";

const TRACKING_TONE: Record<string, "neutral" | "info" | "warning" | "success"> = {
  proposed: "neutral",
  in_progress: "info",
  awaiting_reaudit: "warning",
};

/** Review & Actions → Remediation: human-recorded progress on the
 *  AI-proposed actions for the selected run. Resolution is only ever
 *  decided by a re-audit closing test — this page records progress. */
export default function RemediationBoard() {
  const { projectId = "" } = useParams();
  const { project, runId } = useSelection();
  const id = project || projectId;
  const [actions, setActions] = useState<ActionItem[] | null>(null);
  const [err, setErr] = useState("");

  const load = useCallback(() => {
    setActions(null); setErr("");
    if (!runId) return;
    api.actions(runId).then(setActions)
      .catch((e) => setErr(e?.message ?? String(e)));
  }, [runId]);

  useEffect(load, [load]);

  const base = `/projects/${encodeURIComponent(id)}`;

  return (
    <div>
      <PageHeader title="Remediation"
        subtitle="Human-recorded progress on suggested actions. Only a re-audit closing test verifies resolution."
        actions={
          <Link className="link" to={`${base}/review/comparison`}>
            Open re-audit comparison
          </Link>
        } />
      {!runId && (
        <Card><EmptyState title="No audit run selected"
          message="Choose an audit run in the project header to see its remediation actions." /></Card>
      )}
      {err && <ErrorState message={err} onRetry={load} />}
      {runId && !actions && !err && <LoadingState label="Loading actions…" />}
      {actions && actions.length === 0 && (
        <Card><EmptyState title="No remediation actions"
          message="This run produced no suggested actions." /></Card>
      )}
      {actions && actions.map((a) => {
        const tracking = a.tracking_status ?? "proposed";
        return (
          <Card key={a.finding_id}
                title={<code>{a.finding_id}</code>}>
            <p>
              <Badge tone="info">{a.type}</Badge>{" "}
              <Badge tone="neutral">priority {a.priority}</Badge>{" "}
              <Badge tone={TRACKING_TONE[tracking] ?? "neutral"}>
                tracking: {tracking.replace(/_/g, " ")}
              </Badge>
            </p>
            <p>{a.description}</p>
            {a.closing_test && (
              <p className="hint">Closes when: {a.closing_test}</p>
            )}
            {a.tracking_reviewer && (
              <p className="hint">
                Last update by {a.tracking_reviewer}
                {a.tracking_timestamp ? ` · ${a.tracking_timestamp}` : ""}
              </p>
            )}
            <details>
              <summary>Record remediation progress</summary>
              <RemediationProgressForm runId={runId} action={a}
                                       onSaved={load} />
            </details>
            <p className="hint">
              <Link className="link"
                to={`${base}/audit/findings?run=${encodeURIComponent(runId)}&finding=${encodeURIComponent(a.finding_id)}`}>
                View finding</Link>
              {" · "}
              <StatusBadge value={a.status ?? "proposed"} />
            </p>
          </Card>
        );
      })}
    </div>
  );
}
