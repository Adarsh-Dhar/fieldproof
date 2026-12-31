import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api, ApiError, type DashboardData, type DashboardProject,
} from "../api/client";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import SearchInput from "../components/ui/SearchInput";
import Select from "../components/ui/Select";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import { formatDateTime, projectLocation, runStatusLabel }
  from "../api/dashboardUtils";
import { useAuth } from "../context/AuthContext";

type SortKey = "recent" | "name" | "status";
type ViewMode = "grid" | "table";
const VIEW_KEY = "fp_projects_view";

/** Project directory: every project with its classification, latest audit
 *  and outstanding work. Metadata editing lives in the project workspace
 *  (Overview → Project details); file management lives under Evidence →
 *  Files. */
export default function Projects() {
  const [params] = useSearchParams();
  const { can } = useAuth();
  const needProject = params.get("need_project") === "1";
  const [data, setData] = useState<DashboardData | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [classFilter, setClassFilter] = useState("all");
  const [sort, setSort] = useState<SortKey>("recent");
  const [view, setView] = useState<ViewMode>(() => {
    const stored = localStorage.getItem(VIEW_KEY);
    if (stored === "grid" || stored === "table") return stored;
    // Small screens default to the card grid; the table scrolls.
    return typeof window !== "undefined" && window.innerWidth < 768
      ? "grid" : "grid";
  });

  function changeView(v: ViewMode) {
    setView(v);
    try { localStorage.setItem(VIEW_KEY, v); } catch { /* private mode */ }
  }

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

  const projects = useMemo(() => {
    let list = data?.projects ?? [];
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      list = list.filter((p) =>
        (p.name ?? "").toLowerCase().includes(q) ||
        p.id.toLowerCase().includes(q) ||
        (p.jurisdiction ?? "").toLowerCase().includes(q) ||
        (p.survey_type ?? "").toLowerCase().includes(q));
    }
    if (classFilter !== "all") {
      list = list.filter((p) => p.data_classification === classFilter);
    }
    const sorted = [...list];
    if (sort === "name") {
      sorted.sort((a, b) => (a.name ?? a.id).localeCompare(b.name ?? b.id));
    } else if (sort === "status") {
      sorted.sort((a, b) =>
        (a.latest_run?.status ?? "").localeCompare(b.latest_run?.status ?? ""));
    } else {
      sorted.sort((a, b) => {
        const ta = a.latest_run?.started_at ?? a.latest_run?.created_at ?? "";
        const tb = b.latest_run?.started_at ?? b.latest_run?.created_at ?? "";
        return ta < tb ? 1 : ta > tb ? -1 : 0;
      });
    }
    return sorted;
  }, [data, query, classFilter, sort]);

  const classes = useMemo(() =>
    [...new Set((data?.projects ?? [])
      .map((p) => p.data_classification).filter(Boolean))],
    [data]);

  return (
    <div>
      <PageHeader title="Projects"
        subtitle="All ecological audit projects on this workspace."
        actions={can("projects.manage")
          ? <Link to="/new"><Button>New project</Button></Link>
          : undefined} />

      {needProject && (
        <p className="approval-msg">
          That page needs a project context. Choose a project below, or open
          a project directly — the old links now live inside each project's
          workspace.
        </p>
      )}
      {err && <ErrorState message={err} onRetry={load} />}
      {loading && !data && <LoadingState label="Loading projects…" />}

      {data && (
        <>
          <div className="toolbar">
            <SearchInput placeholder="Search projects…"
              value={query} onChange={(e) => setQuery(e.target.value)}
              aria-label="Search projects" />
            <Select value={classFilter} aria-label="Filter by classification"
              onChange={(e) => setClassFilter(e.target.value)}>
              <option value="all">All classifications</option>
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
            <Select value={sort} aria-label="Sort projects"
              onChange={(e) => setSort(e.target.value as SortKey)}>
              <option value="recent">Recently active</option>
              <option value="name">Name</option>
              <option value="status">Status</option>
            </Select>
            <div className="view-toggle" role="group"
                 aria-label="Project layout">
              <Button size="sm"
                variant={view === "grid" ? "primary" : "secondary"}
                aria-pressed={view === "grid"}
                onClick={() => changeView("grid")}>Grid</Button>
              <Button size="sm"
                variant={view === "table" ? "primary" : "secondary"}
                aria-pressed={view === "table"}
                onClick={() => changeView("table")}>Table</Button>
            </div>
          </div>

          {projects.length === 0 && (
            <Card><EmptyState
              title={data.projects.length === 0 ? "No projects yet" : "No matches"}
              message={data.projects.length === 0
                ? "Create your first ecological audit to get started."
                : "Try a different search or filter."}
              action={data.projects.length === 0 && can("projects.manage") &&
                <Link to="/new"><Button>New project</Button></Link>} />
            </Card>
          )}

          {view === "grid" ? (
            <div className="project-grid">
              {projects.map((p) => <ProjectCardView key={p.id} p={p} />)}
            </div>
          ) : (
            <ProjectTable projects={projects} />
          )}
        </>
      )}
    </div>
  );
}

function ProjectCardView({ p }: { p: DashboardProject }) {
  const outstanding =
    (p.latest_completed_run?.pending_reviews ?? 0) +
    (p.latest_completed_run?.open_evidence_requests ?? 0);
  const status = p.latest_run?.status ?? "no audits";
  const updated = p.latest_run?.started_at ?? p.latest_run?.created_at;
  return (
    <Link to={`/projects/${encodeURIComponent(p.id)}`}
          className="project-card ui-card project-card-link">
      <div className="project-card-head">
        <strong>{p.name || p.id}</strong>
        {p.is_demo && <Badge tone="accent">Demo</Badge>}
        {p.data_classification === "synthetic" &&
          <Badge tone="warning">Synthetic</Badge>}
      </div>
      <p className="hint" style={{ margin: "6px 0" }}>
        {projectLocation(p)}
        {p.survey_type ? ` · ${p.survey_type}` : ""}
        {p.jurisdiction ? ` · ${p.jurisdiction}` : ""}
      </p>
      <p style={{ margin: "4px 0" }}>
        <Badge tone={status === "awaiting_approval" ? "warning"
          : status.includes("fail") ? "danger"
          : status === "completed" || status === "finished" ? "success"
          : "neutral"}>
          {runStatusLabel(p.latest_run)}
        </Badge>
      </p>
      <p className="hint" style={{ margin: "4px 0" }}>
        {outstanding > 0
          ? `${outstanding} outstanding item${outstanding === 1 ? "" : "s"}`
          : p.run_count > 0 ? "No outstanding items" : "No audits yet"}
        {updated ? ` · ${formatDateTime(updated)}` : ""}
      </p>
    </Link>
  );
}

function outstandingCount(p: DashboardProject): number {
  return (p.latest_completed_run?.pending_reviews ?? 0) +
    (p.latest_completed_run?.open_evidence_requests ?? 0) +
    (p.awaiting_approval_runs?.length ?? 0);
}

/** Table presentation of the same filtered project list shown as cards. */
function ProjectTable({ projects }: { projects: DashboardProject[] }) {
  return (
    <Card padded={false}>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Project</th><th>Location</th><th>Survey type</th>
              <th>Classification</th><th>Latest audit</th><th>Status</th>
              <th>Outstanding actions</th><th>Last updated</th><th></th>
            </tr>
          </thead>
          <tbody>
            {projects.map((p) => {
              const outstanding = outstandingCount(p);
              const updated = p.latest_run?.started_at
                ?? p.latest_run?.created_at;
              return (
                <tr key={p.id}>
                  <td>
                    <Link to={`/projects/${encodeURIComponent(p.id)}`}>
                      <strong>{p.name || p.id}</strong>
                    </Link>
                    {p.is_demo && <> <Badge tone="accent">Demo</Badge></>}
                  </td>
                  <td>{projectLocation(p)}</td>
                  <td>{p.survey_type || "—"}</td>
                  <td>{p.data_classification || "—"}</td>
                  <td>
                    {p.latest_completed_run
                      ? <code>{p.latest_completed_run.run_id
                          || p.latest_completed_run.api_run_id}</code>
                      : "—"}
                  </td>
                  <td>
                    <Badge tone={p.latest_run?.status === "awaiting_approval"
                      ? "warning"
                      : p.latest_run?.status?.includes("fail") ? "danger"
                      : p.latest_run?.status === "completed"
                        || p.latest_run?.status === "finished"
                        ? "success" : "neutral"}>
                      {runStatusLabel(p.latest_run)}
                    </Badge>
                  </td>
                  <td>
                    {outstanding > 0
                      ? `${outstanding} outstanding`
                      : p.run_count > 0 ? "None" : "No audits yet"}
                  </td>
                  <td>{formatDateTime(updated)}</td>
                  <td>
                    <Link className="link"
                      to={`/projects/${encodeURIComponent(p.id)}`}>
                      Open
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
