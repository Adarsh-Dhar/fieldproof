import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  api, ApiError, EVIDENCE_CHANGED_EVENT, type DashboardData,
  type ProjectReadiness, type ProjectIn, type RunRef,
} from "../api/client";
import { useSelection } from "../api/selection";
import { useProjectMeta, invalidateProjectMeta }
  from "../components/project/useProjectMeta";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import EmptyState from "../components/ui/EmptyState";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import { formatDateTime, runStatusLabel, severityEntries }
  from "../api/dashboardUtils";
import MethodologyStatus from "../components/MethodologyStatus";

const SEASONS = ["spring", "summer", "autumn", "winter"];
const READINESS_TONE = {
  ready: "success", ready_with_warnings: "warning", blocked: "danger",
} as const;

export default function ProjectOverview() {
  const { projectId = "" } = useParams();
  return <ProjectOverviewInner projectId={projectId} />;
}

function ProjectOverviewInner({ projectId }: { projectId: string }) {
  const id = projectId;
  const { runId, runs } = useSelection();
  const { meta, loading: metaLoading } = useProjectMeta(id);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [dash, setDash] = useState<DashboardData | null>(null);
  const [projectRuns, setProjectRuns] = useState<RunRef[]>([]);
  const [err, setErr] = useState("");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<ProjectIn | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState("");

  const load = useCallback(async () => {
    setErr("");
    const results = await Promise.allSettled([
      api.readiness(id), api.dashboard(), api.projectRuns(id),
    ]);
    if (results[0].status === "fulfilled") setReadiness(results[0].value);
    else setReadiness(null);
    if (results[1].status === "fulfilled") setDash(results[1].value);
    if (results[2].status === "fulfilled") setProjectRuns(results[2].value);
    const failed = results.find((r) => r.status === "rejected") as
      PromiseRejectedResult | undefined;
    if (failed && !dash) {
      setErr(failed.reason instanceof ApiError
        ? failed.reason.message : String(failed.reason));
    }
  }, [id]); // eslint-disable-line

  useEffect(() => { load(); }, [load]);

  // Evidence uploads/deletes change readiness — refresh the overview too.
  useEffect(() => {
    const onEvidenceChanged = (e: Event) => {
      const changed = (e as CustomEvent).detail?.project;
      if (!changed || changed === id) load();
    };
    window.addEventListener(EVIDENCE_CHANGED_EVENT, onEvidenceChanged);
    return () =>
      window.removeEventListener(EVIDENCE_CHANGED_EVENT, onEvidenceChanged);
  }, [id, load]);

  const dp = dash?.projects.find((p) => p.id === id)
    ?? dash?.projects.find((p) => p.name === meta?.name);
  const latestCompleted = dp?.latest_completed_run ?? null;
  const pendingReviews = latestCompleted?.pending_reviews ?? 0;
  const openRequests = latestCompleted?.open_evidence_requests ?? 0;
  // Per-project awaiting runs come from the dashboard's project entry —
  // recent_runs is globally capped, so an older awaiting run could be
  // missed there.
  const awaiting = (dp?.awaiting_approval_runs ?? [])[0] ?? null;
  const pendingReaudit = dash?.pending_reaudit_projects?.find(
    (p) => p.project === id);

  // Next recommended action — first match wins.
  const next = !runs.length
    ? { label: "Upload evidence", to: "evidence/files" }
    : readiness?.status === "blocked"
      ? { label: "Resolve evidence blockers", to: "evidence/quality" }
      : awaiting
        ? { label: "Review audit findings", to: "review/queue" }
        : pendingReaudit
          ? { label: "Run re-audit", to: "review/reaudit" }
          : pendingReviews > 0 || openRequests > 0
            ? { label: "Work the review queue", to: "review/queue" }
            : { label: "Open reports", to: "reports" };

  function startEdit() {
    if (!meta) return;
    setForm({
      name: meta.name ?? id,
      lat: meta.lat ?? 0, lon: meta.lon ?? 0,
      jurisdiction: meta.jurisdiction ?? "England",
      survey_type: meta.survey_type ?? "NBW",
      survey_module_id: meta.survey_module_id,
      timezone: meta.timezone ?? "Europe/London",
      as_of: meta.as_of ?? "",
      required_seasons: meta.required_seasons ?? [],
      data_classification: meta.data_classification ?? "unspecified",
    });
    setEditing(true); setSaveMsg(""); setErr("");
  }

  async function saveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    setSaving(true); setErr(""); setSaveMsg("");
    try {
      await api.updateProject(id,
        { ...form, required_seasons: form.required_seasons ?? [] });
      invalidateProjectMeta(id);
      setEditing(false); setForm(null);
      setSaveMsg("Metadata saved.");
      load();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    } finally {
      setSaving(false);
    }
  }

  const setField = (k: keyof ProjectIn, v: any) =>
    setForm((f) => (f ? { ...f, [k]: v } : f));

  if (metaLoading && !meta) return <LoadingState label="Loading project…" />;

  return (
    <div className="project-overview">
      <PageHeader
        title="Project overview"
        subtitle={`${meta?.name ?? id}${meta?.jurisdiction ? ` · ${meta.jurisdiction}` : ""}${meta?.survey_type ? ` · ${meta.survey_type}` : ""}`}
        actions={
          <Link to={`/projects/${encodeURIComponent(id)}/evidence/files`}>
            <Button>Upload evidence</Button>
          </Link>
        } />
      {err && <ErrorState message={err} onRetry={load} />}
      <MethodologyStatus moduleId={meta?.survey_module_id} />

      <div className="overview-grid">
        <Card title="Evidence readiness">
          {readiness ? (
            <>
              <p>
                <Badge tone={READINESS_TONE[readiness.status]}>
                  {readiness.status.replace(/_/g, " ")}
                </Badge>{" "}
                <span className="hint">
                  {readiness.summary.passed} passed ·{" "}
                  {readiness.summary.warnings} warnings ·{" "}
                  {readiness.summary.blockers} blockers
                </span>
              </p>
              <p>
                <Link className="link"
                      to={`/projects/${encodeURIComponent(id)}/evidence/quality`}>
                  Review quality checks
                </Link>
              </p>
            </>
          ) : (
            <p className="hint">No evidence uploaded yet, or readiness could
              not be checked.</p>
          )}
        </Card>

        <Card title="Latest audit">
          {latestCompleted ? (
            <>
              <p>
                <Badge tone="info">{runStatusLabel(latestCompleted)}</Badge>{" "}
                <span className="hint">
                  {formatDateTime(latestCompleted.finished_at
                    ?? latestCompleted.started_at)}
                </span>
              </p>
              <p className="hint">
                {latestCompleted.findings} findings · {latestCompleted.claims} claims
              </p>
              <div className="severity-mini">
                {severityEntries(latestCompleted.severity_counts)
                  .filter((s) => s.count > 0)
                  .map((s) => (
                    <span key={s.key} className={`sev sev-${s.key}`}>
                      {s.count} {s.label.toLowerCase()}
                    </span>
                  ))}
              </div>
            </>
          ) : (
            <p className="hint">No completed audits yet.</p>
          )}
          <p>
            <Link className="link"
                  to={`/projects/${encodeURIComponent(id)}/audit/summary`}>
              Audit summary
            </Link>
          </p>
        </Card>

        <Card title="Outstanding work">
          <ul className="plain">
            <li>
              <Link to={`/projects/${encodeURIComponent(id)}/review/queue`}>
                {pendingReviews} pending review{pendingReviews === 1 ? "" : "s"}
              </Link>
            </li>
            <li>
              <Link to={`/projects/${encodeURIComponent(id)}/review/queue`}>
                {openRequests} open evidence request{openRequests === 1 ? "" : "s"}
              </Link>
            </li>
            <li>
              {pendingReaudit ? (
                <Link to={`/projects/${encodeURIComponent(id)}/review/reaudit`}>
                  Re-audit required — evidence changed
                </Link>
              ) : (
                <span className="hint">No re-audit pending</span>
              )}
            </li>
          </ul>
        </Card>

        <Card title="Next action">
          <p>
            <Link to={`/projects/${encodeURIComponent(id)}/${next.to}`}
                  className="btn btn-primary btn-md">
              {next.label}
            </Link>
          </p>
          <p className="hint">Selected run:{" "}
            <code>{runId || "none"}</code></p>
        </Card>
      </div>

      <Card title="Project details"
            actions={!editing && meta &&
              <Button variant="secondary" size="sm" onClick={startEdit}>
                Edit metadata
              </Button>}>
        {saveMsg && <p className="ok">{saveMsg}</p>}
        {editing && form ? (
          <form onSubmit={saveEdit}>
            <label>Name <input required value={form.name}
              onChange={(e) => setField("name", e.target.value)} /></label>
            <div className="row">
              <label>Latitude <input required type="number" step="any"
                value={form.lat}
                onChange={(e) => setField("lat", +e.target.value)} /></label>
              <label>Longitude <input required type="number" step="any"
                value={form.lon}
                onChange={(e) => setField("lon", +e.target.value)} /></label>
            </div>
            <label>Assessment date (optional) <input type="date"
              value={form.as_of}
              onChange={(e) => setField("as_of", e.target.value)} /></label>
            <fieldset>
              <legend>Required seasons</legend>
              {SEASONS.map((s) => (
                <label key={s} className="inline">
                  <input type="checkbox"
                    checked={(form.required_seasons ?? []).includes(s)}
                    onChange={(e) => setField("required_seasons",
                      e.target.checked
                        ? [...(form.required_seasons ?? []), s]
                        : (form.required_seasons ?? []).filter((x) => x !== s))} />
                  {s}
                </label>
              ))}
            </fieldset>
            <label>Data classification
              <select value={form.data_classification}
                onChange={(e) => setField("data_classification", e.target.value)}>
                <option value="synthetic">synthetic</option>
                <option value="real">real</option>
                <option value="unspecified">unspecified</option>
              </select>
            </label>
            <Button disabled={saving}>{saving ? "Saving…" : "Save changes"}</Button>{" "}
            <Button type="button" variant="ghost" disabled={saving}
              onClick={() => { setEditing(false); setForm(null); setErr(""); }}>
              Cancel
            </Button>
          </form>
        ) : meta ? (
          <dl className="meta">
            <dt>Name</dt><dd>{meta.name}</dd>
            <dt>Location</dt><dd>{meta.lat}, {meta.lon}</dd>
            <dt>Jurisdiction</dt><dd>{meta.jurisdiction}</dd>
            <dt>Survey type</dt><dd>{meta.survey_type}</dd>
            <dt>Timezone</dt><dd>{meta.timezone}</dd>
            <dt>As of</dt><dd>{meta.as_of || "—"}</dd>
            <dt>Required seasons</dt>
            <dd>{(meta.required_seasons ?? []).join(", ") || "—"}</dd>
            <dt>Data classification</dt>
            <dd>{meta.data_classification ?? "—"}</dd>
          </dl>
        ) : (
          <p className="hint">Project metadata unavailable.</p>
        )}
      </Card>

      <Card title={`Audit runs (${projectRuns.length})`}>
        {projectRuns.length === 0 && (
          <EmptyState title="No audit runs yet"
            message="Upload evidence, then run the first audit from the Audit section." />
        )}
        {projectRuns.length > 0 && (
          <table>
            <thead>
              <tr><th>Run</th><th>Status</th><th>Created</th><th></th></tr>
            </thead>
            <tbody>
              {projectRuns.slice().reverse().map((r) => (
                <tr key={r.api_run_id}>
                  <td><code>{r.run_id || r.api_run_id}</code></td>
                  <td><Badge tone="neutral">{r.status}</Badge></td>
                  <td>{formatDateTime(r.created_at)}</td>
                  <td>
                    <Link className="link"
                          to={`/projects/${encodeURIComponent(id)}/audit/findings?run=${encodeURIComponent(r.api_run_id)}`}>
                      Open
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
