import { useCallback, useEffect, useState } from "react";
import {
  api, ApiError,
  type BioDataset, type BioLink, type BioNbnResult, type BioQuery,
  type BioQueryResult, type BioRecord, type BioStatus,
} from "../api/client";
import { useAuth } from "../context/AuthContext";
import PageHeader from "../components/ui/PageHeader";
import Card from "../components/ui/Card";
import Badge from "../components/ui/Badge";
import Button from "../components/ui/Button";
import Input from "../components/ui/Input";
import Select from "../components/ui/Select";
import LoadingState from "../components/ui/LoadingState";
import ErrorState from "../components/ui/ErrorState";
import EmptyState from "../components/ui/EmptyState";
import Modal from "../components/ui/Modal";

function licenceTone(cls?: string) {
  switch (cls) {
    case "permissive": return "success" as const;
    case "attribution_required": return "warning" as const;
    case "restricted": return "danger" as const;
    default: return "neutral" as const;
  }
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(url);
}

/** Biodiversity Intelligence: external reference datasets (NBN Atlas, GBIF,
 *  Natural England, …) as lookup context. Records are never project survey
 *  evidence; licences are shown per record and exports always carry them. */
export default function Biodiversity() {
  const { can } = useAuth();
  const [status, setStatus] = useState<BioStatus | null>(null);
  const [datasets, setDatasets] = useState<BioDataset[]>([]);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
  const [importMsg, setImportMsg] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const [s, d] = await Promise.all([api.bioStatus(), api.bioDatasets()]);
      setStatus(s); setDatasets(d.datasets ?? []);
    } catch (e) {
      if (e instanceof ApiError && (e.status === 403 || e.status === 401)) {
        setErr("You do not have permission to view biodiversity reference data.");
      } else {
        setErr(e instanceof ApiError ? e.message : String(e));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function runImport() {
    setImporting(true); setImportMsg(""); setErr("");
    try {
      const r = await api.bioImport();
      setImportMsg(`Import finished at ${r.at}.`);
      await load();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally {
      setImporting(false);
    }
  }

  return (
    <div>
      <PageHeader title="Biodiversity Intelligence"
        subtitle="External reference datasets (NBN Atlas, GBIF, Natural England and others) as lookup context. These records are never project survey evidence." />
      {loading && <LoadingState />}
      {err && <ErrorState message={err} onRetry={load} />}
      {status && !status.available && !err && (
        <Card title="Reference database">
          <EmptyState title="No reference data imported"
            message={status.message ||
              "Populate the reference database with reference_data/bootstrap_reference_data.py, then use Run import to rebuild from existing raw downloads."} />
          {can("projects.manage") && (
            <p>
              <Button onClick={runImport} disabled={importing}>
                {importing ? "Importing…" : "Run import"}
              </Button>{" "}
              <span className="hint">Runs normalize + SQLite import from the
                data directory's raw downloads; it does not fetch new files.</span>
            </p>
          )}
          {importMsg && <p className="ok">{importMsg}</p>}
        </Card>
      )}
      {status?.available && (
        <>
          <StatusCard status={status} />
          <DatasetsCard datasets={datasets} />
          <SearchCard datasets={datasets} />
          {status.nbn_enabled && <NbnCard />}
          <LinksCard />
        </>
      )}
    </div>
  );
}

function StatusCard({ status }: { status: BioStatus }) {
  return (
    <Card title="Reference database">
      <dl className="meta">
        <dt>Provider</dt><dd>{status.provider ?? "local"}</dd>
        <dt>Database</dt><dd><code>{status.db_path}</code></dd>
        <dt>Datasets</dt><dd>{status.datasets}</dd>
        <dt>Records</dt><dd>{status.records.toLocaleString()}</dd>
        <dt>Preview-only records</dt><dd>{status.preview_records.toLocaleString()}</dd>
        {status.packaged_fallback && (
          <><dt>Note</dt><dd>Using the packaged starter database — run an
            import to use downloaded data.</dd></>
        )}
      </dl>
      <p className="hint">All records carry not_project_survey_evidence=true.
        Licence class is shown per record; review before reuse.</p>
    </Card>
  );
}

function DatasetsCard({ datasets }: { datasets: BioDataset[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card title={`Datasets (${datasets.length})`}>
      {datasets.length === 0 ? (
        <EmptyState title="No datasets registered" />
      ) : (
        <table>
          <thead>
            <tr><th>Dataset</th><th>Provider</th><th>Groups</th>
                <th>Records</th><th>Licence</th><th></th></tr>
          </thead>
          <tbody>
            {datasets.map((d) => (
              <tr key={d.source_id}>
                <td>
                  {d.title || d.source_id}
                  {d.quality_status && d.quality_status !== "complete_dataset" && (
                    <> <Badge tone="warning">{d.quality_status.replace(/_/g, " ")}</Badge></>)}
                  {d.landing_url && (
                    <> <a href={d.landing_url} target="_blank" rel="noreferrer">↗</a></>)}
                </td>
                <td>{d.provider}</td>
                <td>{(d.organism_groups ?? []).join(", ") || "—"}</td>
                <td>{d.record_count.toLocaleString()}
                  {d.preview_records > 0 &&
                    <span className="hint"> ({d.preview_records} preview)</span>}</td>
                <td><Badge tone={licenceTone(d.licence_class)}>{d.licence || "unspecified"}</Badge></td>
                <td>
                  <Button size="sm" variant="ghost"
                    onClick={() => setOpen(open === d.source_id ? null : d.source_id)}>
                    {open === d.source_id ? "Hide" : "Details"}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {open && (() => {
        const d = datasets.find((x) => x.source_id === open);
        if (!d) return null;
        return (
          <dl className="meta" style={{ marginTop: "0.75rem" }}>
            <dt>Period</dt><dd>{d.period || "—"}</dd>
            <dt>Format</dt><dd>{d.format || "—"}</dd>
            <dt>Access</dt><dd>{d.access_mode || "—"}
              {d.access_status && <span className="hint"> ({d.access_status})</span>}
              {d.commercial_use_allowed === false &&
                <Badge tone="warning">non-commercial</Badge>}
              {d.requires_permission &&
                <Badge tone="neutral">permission required</Badge>}</dd>
            <dt>Data quality</dt>
            <dd>{(d.quality_status || "complete_dataset").replace(/_/g, " ")}
              <span className="hint"> — reference data is not a
                comprehensive UK species-record database; sampled,
                preview and provider-gated sources are labelled.</span></dd>
            <dt>Attribution</dt><dd>{d.attribution || "—"}</dd>
            <dt>Licence URL</dt>
            <dd>{d.licence_url
              ? <a href={d.licence_url} target="_blank" rel="noreferrer">{d.licence_url}</a>
              : "—"}</dd>
            {d.caveats?.length > 0 && (
              <><dt>Caveats</dt>
                <dd><ul className="plain">
                  {d.caveats.map((c, i) => <li key={i}>{c}</li>)}
                </ul></dd></>)}
          </dl>
        );
      })()}
    </Card>
  );
}

const EMPTY_QUERY: BioQuery = { limit: 50, include_preview: true };

function SearchCard({ datasets }: { datasets: BioDataset[] }) {
  const { can } = useAuth();
  const [q, setQ] = useState<BioQuery>(EMPTY_QUERY);
  const [result, setResult] = useState<BioQueryResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [detail, setDetail] = useState<BioRecord | null>(null);
  const [linkFor, setLinkFor] = useState<BioRecord | null>(null);
  const [linkMsg, setLinkMsg] = useState("");

  async function search(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true); setErr(""); setLinkMsg("");
    try {
      setResult(await api.bioRecords(q));
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  }

  async function exportCsv() {
    setErr("");
    try {
      const blob = await api.bioExport(q);
      downloadBlob(blob, "biodiversity_reference_export.csv");
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    }
  }

  async function openDetail(rec: BioRecord) {
    try {
      setDetail(await api.bioRecord(rec.record_id));
    } catch {
      setDetail(rec);
    }
  }

  return (
    <Card title="Search reference records"
      actions={can("biodiversity.export") && result && result.records.length > 0
        ? <Button size="sm" variant="secondary" onClick={exportCsv}>
            Export CSV</Button>
        : undefined}>
      <form onSubmit={search}>
        <div className="row">
          <label>Scientific or common name
            <Input value={q.scientific_name ?? ""}
              onChange={(e) => setQ({ ...q, scientific_name: e.target.value })}
              placeholder="e.g. Pipistrellus pipistrellus" />
          </label>
          <label>Taxon group
            <Input value={q.taxon_group ?? ""}
              onChange={(e) => setQ({ ...q, taxon_group: e.target.value })}
              placeholder="e.g. bat, bryophyte" />
          </label>
          <label>Dataset
            <Select value={q.source_id ?? ""}
              onChange={(e) => setQ({ ...q, source_id: e.target.value })}>
              <option value="">All datasets</option>
              {datasets.map((d) => (
                <option key={d.source_id} value={d.source_id}>
                  {d.title || d.source_id}</option>))}
            </Select>
          </label>
          <label>Data type
            <Select value={q.record_kind ?? ""}
              onChange={(e) => setQ({ ...q, record_kind: e.target.value })}>
              <option value="">All types</option>
              <option value="occurrence">Occurrence</option>
              <option value="survey_metric">Survey metric</option>
              <option value="monitoring_site">Monitoring site</option>
              <option value="distribution_summary">Distribution summary</option>
              <option value="taxonomy_reference">Taxonomy reference</option>
            </Select>
          </label>
          <label>Provider
            <Input value={q.source_provider ?? ""}
              onChange={(e) => setQ({ ...q, source_provider: e.target.value })}
              placeholder="e.g. BTO, PTES, UKBMS" />
          </label>
          <label>Verification
            <Select value={q.verification_status ?? ""}
              onChange={(e) => setQ({ ...q, verification_status: e.target.value })}>
              <option value="">Any</option>
              <option value="verified">Verified</option>
              <option value="unconfirmed">Unconfirmed</option>
              <option value="not_supplied_by_adapter">Not supplied</option>
            </Select>
          </label>
          <label>Spatial resolution (m)
            <Select value={q.spatial_resolution_m ?? ""}
              onChange={(e) => setQ({ ...q,
                spatial_resolution_m: e.target.value === "" ? undefined : Number(e.target.value) })}>
              <option value="">Any</option>
              <option value={10}>10 m</option>
              <option value={100}>100 m</option>
              <option value={1000}>1 km</option>
              <option value={10000}>10 km</option>
              <option value={20000}>20 km</option>
              <option value={50000}>50 km</option>
            </Select>
          </label>
        </div>
        <div className="row">
          <label>Latitude
            <Input type="number" step="any" value={q.lat ?? ""}
              onChange={(e) => setQ({ ...q,
                lat: e.target.value === "" ? undefined : Number(e.target.value) })} />
          </label>
          <label>Longitude
            <Input type="number" step="any" value={q.lon ?? ""}
              onChange={(e) => setQ({ ...q,
                lon: e.target.value === "" ? undefined : Number(e.target.value) })} />
          </label>
          <label>Radius (km)
            <Input type="number" step="any" min="0" max="500"
              value={q.radius_km ?? 5}
              onChange={(e) => setQ({ ...q, radius_km: Number(e.target.value) })} />
          </label>
          <label>Date from
            <Input type="date" value={q.date_from ?? ""}
              onChange={(e) => setQ({ ...q, date_from: e.target.value })} />
          </label>
          <label>Date to
            <Input type="date" value={q.date_to ?? ""}
              onChange={(e) => setQ({ ...q, date_to: e.target.value })} />
          </label>
        </div>
        <p>
          <label className="hint">
            <input type="checkbox" checked={q.include_preview !== false}
              onChange={(e) => setQ({ ...q, include_preview: e.target.checked })} />{" "}
            Include preview-only records
          </label>{" "}
          <Button type="submit" disabled={busy}>
            {busy ? "Searching…" : "Search"}
          </Button>
        </p>
      </form>
      {err && <p className="error">{err}</p>}
      {result && (
        <>
          <p className="hint">
            {result.count} record(s) shown
            {result.total != null && ` of ~${result.total}`}
            {result.error ? ` — ${result.error}` : ""}
          </p>
          {result.records.length === 0 ? (
            <EmptyState title="No matching records"
              message="Try widening the radius or clearing filters. Absence of a match is not evidence of absence." />
          ) : (
            <table>
              <thead>
                <tr><th>Taxon</th><th>Date</th><th>Location</th>
                    <th>Dataset</th><th>Licence</th><th></th></tr>
              </thead>
              <tbody>
                {result.records.map((r) => (
                  <tr key={r.record_id}>
                    <td>
                      <em>{r.scientific_name || "—"}</em>
                      {r.common_name && <div className="hint">{r.common_name}</div>}
                      {r.is_preview_record &&
                        <Badge tone="warning">preview</Badge>}
                      {r.record_kind === "distribution_summary" &&
                        <Badge tone="info">distribution</Badge>}
                      {r.record_kind === "survey_metric" &&
                        <Badge tone="info">metric</Badge>}
                    </td>
                    <td>{r.event_date || "—"}</td>
                    <td>
                      {r.latitude != null && r.longitude != null
                        ? `${Number(r.latitude).toFixed(4)}, ${Number(r.longitude).toFixed(4)}`
                        : "—"}
                      {r.distance_km != null &&
                        <div className="hint">{r.distance_km} km</div>}
                      {r.spatial_resolution_m != null &&
                        <div className="hint">±{r.spatial_resolution_m} m grid</div>}
                    </td>
                    <td>{r.dataset_title || r.source_id}</td>
                    <td><Badge tone={licenceTone(r.licence_class)}>
                      {r.licence || "unspecified"}</Badge></td>
                    <td>
                      <Button size="sm" variant="ghost"
                        onClick={() => openDetail(r)}>View</Button>{" "}
                      {can("biodiversity.link") && (
                        <Button size="sm" variant="secondary"
                          onClick={() => { setLinkFor(r); setLinkMsg(""); }}>
                          Link</Button>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      <Modal open={!!detail} onClose={() => setDetail(null)}
        title={detail?.scientific_name || "Reference record"}>
        {detail && (
          <dl className="meta">
            <dt>Record ID</dt><dd><code>{detail.record_id}</code></dd>
            <dt>Source</dt><dd>{detail.source_provider} — {detail.dataset_title}</dd>
            <dt>Record type</dt><dd>{detail.record_kind || "—"}</dd>
            <dt>Event date</dt><dd>{detail.event_date || "—"}</dd>
            <dt>Coordinates</dt>
            <dd>{detail.latitude != null && detail.longitude != null
              ? `${detail.latitude}, ${detail.longitude}` : "—"}
              {detail.coordinate_uncertainty_m != null &&
                ` (±${detail.coordinate_uncertainty_m} m)`}
              {detail.spatial_resolution_m != null &&
                ` — ${detail.spatial_resolution_m} m grid`}
              {detail.grid_reference &&
                <div className="hint">grid ref: {detail.grid_reference}</div>}</dd>
            {detail.record_confidentiality && (
              <><dt>Confidentiality</dt><dd>{detail.record_confidentiality}</dd></>)}
            <dt>Quantity</dt><dd>{detail.quantity ?? "—"} {detail.quantity_type ?? ""}</dd>
            <dt>Basis</dt><dd>{detail.basis_of_record || "—"}</dd>
            <dt>Verification</dt><dd>{detail.verification_status || "not supplied"}</dd>
            <dt>Licence</dt>
            <dd>{detail.licence || "unspecified"}
              {detail.licence_url && (
                <> — <a href={detail.licence_url} target="_blank" rel="noreferrer">terms</a></>)}
            </dd>
            <dt>Attribution</dt><dd>{detail.attribution || "—"}</dd>
            <dt>Links</dt>
            <dd>
              {detail.dataset_url &&
                <a href={detail.dataset_url} target="_blank" rel="noreferrer">dataset </a>}
              {detail.record_url &&
                <a href={detail.record_url} target="_blank" rel="noreferrer">record</a>}
            </dd>
            <dt>Limitations</dt><dd>{detail.data_limitations || "—"}</dd>
          </dl>
        )}
      </Modal>
      <LinkModal record={linkFor} onClose={() => setLinkFor(null)}
        onDone={(m) => { setLinkFor(null); setLinkMsg(m); }} />
      {linkMsg && <p className="ok">{linkMsg}</p>}
    </Card>
  );
}

function LinkModal({ record, onClose, onDone }: {
  record: BioRecord | null; onClose: () => void;
  onDone: (msg: string) => void;
}) {
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState("");
  const [runId, setRunId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (record) {
      setProject(""); setRunId(""); setNote(""); setErr("");
      api.listProjects().then(setProjects).catch(() => setProjects([]));
    }
  }, [record]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!record) return;
    setBusy(true); setErr("");
    try {
      await api.bioLinkCreate({
        record_id: record.record_id,
        project: project || undefined,
        run_id: runId || undefined,
        note: note || undefined,
      });
      onDone(`Linked ${record.record_id}.`);
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={!!record} onClose={onClose}
      title="Link reference record"
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={submit} disabled={busy}>
          {busy ? "Linking…" : "Create link"}</Button>
      </>}>
      <form onSubmit={submit}>
        <p className="hint">Link <code>{record?.record_id}</code> to a
          project or audit run as external context. Links never make the
          record survey evidence.</p>
        <label>Project
          <Select value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">— none —</option>
            {projects.map((p) => <option key={p} value={p}>{p}</option>)}
          </Select>
        </label>
        <label>Audit run ID <span className="hint">(optional)</span>
          <Input value={runId} onChange={(e) => setRunId(e.target.value)}
            placeholder="internal or API run id" />
        </label>
        <label>Note
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        {err && <p className="error">{err}</p>}
      </form>
    </Modal>
  );
}

function NbnCard() {
  const [q, setQ] = useState({ lat: "", lon: "", radius_km: 5,
    scientific_name: "", limit: 50 });
  const [result, setResult] = useState<BioNbnResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function search(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      setResult(await api.bioNbnSearch({
        lat: Number(q.lat), lon: Number(q.lon),
        radius_km: q.radius_km,
        scientific_name: q.scientific_name || undefined,
        limit: q.limit,
      }));
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Live NBN Atlas search">
      <p className="hint">Queries records-ws.nbnatlas.org directly. Results
        are third-party context only — never stored as project evidence.</p>
      <form onSubmit={search}>
        <div className="row">
          <label>Latitude
            <Input required type="number" step="any" value={q.lat}
              onChange={(e) => setQ({ ...q, lat: e.target.value })} />
          </label>
          <label>Longitude
            <Input required type="number" step="any" value={q.lon}
              onChange={(e) => setQ({ ...q, lon: e.target.value })} />
          </label>
          <label>Radius (km)
            <Input type="number" step="any" min="0.1" max="50"
              value={q.radius_km}
              onChange={(e) => setQ({ ...q, radius_km: Number(e.target.value) })} />
          </label>
          <label>Species (optional)
            <Input value={q.scientific_name}
              onChange={(e) => setQ({ ...q, scientific_name: e.target.value })} />
          </label>
        </div>
        <Button type="submit" disabled={busy}>
          {busy ? "Searching…" : "Search NBN Atlas"}
        </Button>
      </form>
      {err && <p className="error">{err}</p>}
      {result && (
        <>
          <p className="hint">{result.count} record(s)
            {result.truncated && " (truncated — refine the query)"} —
            retrieved {result.retrieved_at}</p>
          <p className="hint">{result.disclaimer}</p>
          {result.records.length === 0 ? (
            <EmptyState title="No records returned" />
          ) : (
            <table>
              <thead>
                <tr><th>Taxon</th><th>Date</th><th>Coordinates</th>
                    <th>Dataset</th><th>Licence</th></tr>
              </thead>
              <tbody>
                {result.records.map((r) => (
                  <tr key={r.record_id}>
                    <td><em>{r.scientific_name || "—"}</em>
                      {r.common_name && <div className="hint">{r.common_name}</div>}</td>
                    <td>{r.event_date || "—"}</td>
                    <td>{r.latitude != null && r.longitude != null
                      ? `${Number(r.latitude).toFixed(4)}, ${Number(r.longitude).toFixed(4)}`
                      : "—"}</td>
                    <td>{r.dataset_title || "—"}</td>
                    <td>{r.licence || "unspecified"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </Card>
  );
}

function LinksCard() {
  const [links, setLinks] = useState<BioLink[] | null>(null);
  const [project, setProject] = useState("");
  const [runId, setRunId] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    setErr("");
    try {
      const r = await api.bioLinks({
        project: project || undefined, run_id: runId || undefined });
      setLinks(r.links);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
      setLinks([]);
    }
  }, [project, runId]);

  useEffect(() => { load(); }, [load]);

  return (
    <Card title="Record links">
      <div className="row">
        <label>Project filter
          <Input value={project} placeholder="all projects"
            onChange={(e) => setProject(e.target.value)} />
        </label>
        <label>Run ID filter
          <Input value={runId} placeholder="all runs"
            onChange={(e) => setRunId(e.target.value)} />
        </label>
      </div>
      {err && <p className="error">{err}</p>}
      {links === null ? <LoadingState /> : links.length === 0 ? (
        <EmptyState title="No links yet"
          message="Link reference records to projects or audit runs from the search results above." />
      ) : (
        <table>
          <thead>
            <tr><th>Record</th><th>Project</th><th>Run</th>
                <th>Note</th><th>Created</th></tr>
          </thead>
          <tbody>
            {links.map((l) => (
              <tr key={l.link_id}>
                <td><code>{l.record_id}</code></td>
                <td>{l.project || "—"}</td>
                <td>{l.run_id || "—"}</td>
                <td>{l.note || "—"}</td>
                <td>{l.created_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
