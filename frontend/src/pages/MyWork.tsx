import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api, ApiError, type DashboardData, type DashboardProject,
  type DashboardRun,
} from "../api/client";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import DataTable from "../components/ui/DataTable";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import { formatDateTime } from "../api/dashboardUtils";

type Category = "all" | "reviews" | "evidence" | "approvals" | "reaudits";

const CATEGORIES: { key: Category; label: string }[] = [
  { key: "all", label: "All" },
  { key: "reviews", label: "Reviews" },
  { key: "evidence", label: "Evidence requests" },
  { key: "approvals", label: "Approvals" },
  { key: "reaudits", label: "Re-audits" },
];

interface ProjectActions {
  project: DashboardProject;
  reviews: number;
  reviewRun: DashboardRun | null;
  evidence: number;
  approvals: DashboardRun[];
  reaudit: { api_run_id: string } | null;
}

/** Cross-project action centre built from the dashboard aggregate. Rows
 *  are per-project pending work — the backend does not track individual
 *  task assignments, so this is not a personal task list. Every action
 *  links to the exact project and audit run it belongs to. */
export default function MyWork() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [searchParams] = useSearchParams();
  const initialFilter = searchParams.get("filter") ?? "all";
  const [category, setCategory] = useState<Category>(
    CATEGORIES.some((c) => c.key === initialFilter)
      ? initialFilter as Category : "all");

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      setData(await api.dashboard());
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const s = data?.summary;
  const pbase = (p: string) => `/projects/${encodeURIComponent(p)}`;
  const runQs = (r?: DashboardRun | null) =>
    r?.api_run_id ? `?run=${encodeURIComponent(r.api_run_id)}` : "";

  const rows = useMemo<ProjectActions[]>(() => {
    if (!data) return [];
    const reauditByProject = new Map(
      (data.pending_reaudit_projects ?? [])
        .map((p) => [p.project, p]));
    return data.projects.map((p) => {
      const completed = p.latest_completed_run ?? null;
      return {
        project: p,
        reviews: completed?.pending_reviews ?? 0,
        reviewRun: completed,
        evidence: completed?.open_evidence_requests ?? 0,
        approvals: p.awaiting_approval_runs ?? [],
        reaudit: reauditByProject.get(p.id) ?? null,
      };
    });
  }, [data]);

  const hasWork = (r: ProjectActions, c: Category) =>
    c === "all" ?
      r.reviews + r.evidence + r.approvals.length + (r.reaudit ? 1 : 0) > 0 :
    c === "reviews" ? r.reviews > 0 :
    c === "evidence" ? r.evidence > 0 :
    c === "approvals" ? r.approvals.length > 0 :
    !!r.reaudit;

  const visible = rows.filter((r) => hasWork(r, category));

  const metricCards: { key: Category; label: string; count: number;
                       hint: string }[] = s ? [
    { key: "reviews", label: "Pending reviews", count: s.pending_reviews,
      hint: "Findings awaiting an ecologist decision" },
    { key: "evidence", label: "Evidence requests",
      count: s.open_evidence_requests,
      hint: "Open requests for additional evidence" },
    { key: "approvals", label: "Approvals", count: s.awaiting_approval,
      hint: "Audits paused at the human approval step" },
    { key: "reaudits", label: "Re-audits", count: s.pending_reaudits ?? 0,
      hint: "Evidence changed since the last audit" },
  ] : [];

  function cellCount(n: number, singular: string) {
    return n > 0 ? `${n} ${singular}${n === 1 ? "" : "s"}` : "—";
  }

  return (
    <div>
      <PageHeader title="My Work"
        subtitle={"Outstanding actions across all projects. Counts are " +
          "project-level — FieldProof does not track individual task " +
          "assignments."}
        actions={<button onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>} />
      {err && <ErrorState message={err} onRetry={load} />}
      {loading && !data && <LoadingState />}
      {data && (
        <>
          <div className="metric-grid">
            {metricCards.map((g) => (
              <button key={g.label} type="button"
                className={`card metric-card dashboard-click${category === g.key ? " metric-active" : ""}`}
                onClick={() => setCategory(
                  category === g.key ? "all" : g.key)}
                title={g.hint}
                aria-pressed={category === g.key}>
                <div className="metric-value">{g.count}</div>
                <div className="metric-label">{g.label}</div>
              </button>
            ))}
          </div>
          <p className="hint">
            Select a metric to filter the list below.
          </p>

          <Card title="Outstanding actions"
            actions={
              <div className="row" role="group" aria-label="Filter actions">
                {CATEGORIES.map((c) => (
                  <Button key={c.key} size="sm"
                    variant={category === c.key ? "primary" : "secondary"}
                    aria-pressed={category === c.key}
                    onClick={() => setCategory(c.key)}>
                    {c.label}
                  </Button>
                ))}
              </div>
            }>
            {visible.length === 0 ? (
              <EmptyState
                title={rows.length === 0 ? "No projects yet" : "Nothing outstanding"}
                message={rows.length === 0
                  ? "Create a project to start your review and approval workflow."
                  : "No projects have pending reviews, evidence requests, approvals or re-audits."} />
            ) : (
              <DataTable
                head={["Project", "Reviews", "Evidence requests",
                       "Approval", "Re-audit", ""]}>
                {visible.map(({ project: p, reviews, reviewRun, evidence,
                                approvals, reaudit }) => (
                  <tr key={p.id}>
                    <td>
                      <Link to={pbase(p.id)}>{p.name || p.id}</Link>
                      {p.is_demo && <> <Badge tone="accent">Demo</Badge></>}
                    </td>
                    <td>
                      {reviews > 0 && reviewRun ? (
                        <Link to={`${pbase(p.id)}/review/queue${runQs(reviewRun)}`}>
                          {cellCount(reviews, "review")}
                        </Link>
                      ) : cellCount(reviews, "review")}
                    </td>
                    <td>
                      {evidence > 0 && reviewRun ? (
                        <Link to={`${pbase(p.id)}/review/queue${runQs(reviewRun)}`}>
                          {cellCount(evidence, "request")}
                        </Link>
                      ) : cellCount(evidence, "request")}
                    </td>
                    <td>
                      {approvals.length === 0 && "—"}
                      {approvals.map((r) => (
                        <div key={r.api_run_id}>
                          <Link to={`${pbase(p.id)}/review/approval${runQs(r)}`}>
                            Pending
                          </Link>
                          <span className="hint">
                            {" "}{formatDateTime(r.started_at ?? r.created_at)}
                          </span>
                        </div>
                      ))}
                    </td>
                    <td>
                      {reaudit ? (
                        <Link to={`${pbase(p.id)}/review/reaudit` +
                          `?run=${encodeURIComponent(reaudit.api_run_id)}`}>
                          Required
                        </Link>
                      ) : "—"}
                    </td>
                    <td>
                      <Link to={pbase(p.id)}>Open project</Link>
                    </td>
                  </tr>
                ))}
              </DataTable>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
