// Thin API client for the FieldProof FastAPI backend. No business logic here —
// the backend owns all audit state; this only transports it.

import { getAuth0Token } from "../auth0";

// `||` not `??`: Docker builds bake VITE_API_URL="" (empty but defined)
// when the ARG is unset — an empty base would send API calls to SPA
// routes that return index.html instead of JSON.
const BASE = (import.meta as any).env?.VITE_API_URL || "/api";
// Bearer token minted by POST /auth/session. The shared API key itself is
// never stored in or shipped with the frontend bundle.
const TOKEN_KEY = "fp_token";
const USER_KEY = "fp_user";

// Dispatched on window after a project's evidence files are uploaded or
// deleted so readiness badges and next-step hints can refresh without a
// page reload. detail: { project: string }.
export const EVIDENCE_CHANGED_EVENT = "fieldproof:evidence-changed";
export function notifyEvidenceChanged(project: string) {
  window.dispatchEvent(new CustomEvent(EVIDENCE_CHANGED_EVENT,
                                       { detail: { project } }));
}

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? "";
}
export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export interface SessionUser {
  user_id: string;
  full_name: string;
  email: string;
  role: string;
  status: string;
  credentials_status?: string;
  is_user?: boolean;
}

export function getCurrentUser(): SessionUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) as SessionUser : null;
  } catch { return null; }
}
export function setCurrentUser(user: SessionUser | null) {
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  else localStorage.removeItem(USER_KEY);
}
export function signOut() {
  setToken("");
  setCurrentUser(null);
}
/** Reviewer name to prefill forms with — the signed-in user's name, or ""
 *  for service-key/anonymous sessions (the server derives identity anyway). */
export function currentReviewerName(): string {
  return getCurrentUser()?.full_name ?? "";
}
/** True when the caller is an authenticated individual user (not the
 *  shared service key or an anonymous dev session). Review forms use the
 *  server-derived identity and hide self-declared reviewer fields. */
export function isSessionUser(): boolean {
  return getCurrentUser()?.is_user === true;
}

/** Normalized API error: never a raw HTTP dump, always user-facing text. */
export class ApiError extends Error {
  status: number;
  code: string;
  retryAfterSeconds: number | null;
  network: boolean;
  constructor(status: number, code: string, message: string,
              retryAfterSeconds: number | null = null,
              network = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
    this.network = network;
  }
}

const STATUS_MESSAGES: Record<number, string> = {
  400: "Unsupported or invalid file. Check the accepted formats and try again.",
  401: "Your session expired. Please sign in again.",
  404: "The selected project no longer exists.",
  409: "File already exists. Existing evidence was preserved.",
  413: "File exceeds the 50 MB limit.",
  422: "File content could not be validated.",
  429: "Upload rate limit reached. Upload paused; retry later.",
  500: "Server encountered an unexpected error.",
};

function friendlyMessage(status: number, detail: any,
                         hadToken = false): { code: string; message: string } {
  if (detail && typeof detail === "object") {
    const code = String(detail.code ?? "");
    const message = String(detail.message ?? "");
    if (message) return { code, message };
    if (code === "UPLOAD_RATE_LIMITED")
      return { code, message: STATUS_MESSAGES[429] };
    return { code: code || `HTTP_${status}`, message: STATUS_MESSAGES[status] ?? `Request failed (${status}).` };
  }
  const text = typeof detail === "string" ? detail : "";
  // Auth failures: a 401 on a request that carried a session token means
  // the session expired — say so. A 401 with no token (e.g. a login
  // attempt) keeps the backend's specific reason ("invalid email or
  // password", "invalid API key").
  if (status === 401) {
    if (hadToken) return { code: "UNAUTHORIZED",
      message: STATUS_MESSAGES[401] };
    return { code: "UNAUTHORIZED",
      message: text || STATUS_MESSAGES[401] };
  }
  return { code: `HTTP_${status}`, message: text || STATUS_MESSAGES[status] || `Request failed (${status}).` };
}

/** Bearer token for API calls: Auth0 SSO token when signed in via SSO,
 *  otherwise the stored FieldProof session token. */
async function accessToken(): Promise<string> {
  return (await getAuth0Token()) ?? getToken();
}

// Credential-minting endpoints are public: a stale bearer token must not
// be attached (it would make a bad-password 401 look like an expired
// session) and their 401s are credential failures, not session expiry.
const PUBLIC_AUTH_PATHS = ["/auth/session", "/auth/login", "/auth/register"];

async function req<T = any>(path: string, opts: RequestInit = {},
                          acceptedFailureStatuses: number[] = []): Promise<T> {
  const token = await accessToken();
  const isPublicAuth = PUBLIC_AUTH_PATHS.some((p) => path.startsWith(p));
  const hadToken = !!token && !isPublicAuth;
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...opts,
      headers: {
        ...(opts.body && !(opts.body instanceof FormData)
          ? { "Content-Type": "application/json" }
          : {}),
        ...(hadToken ? { Authorization: `Bearer ${token}` } : {}),
        ...(opts.headers ?? {}),
      },
    });
  } catch (e: any) {
    throw new ApiError(0, "NETWORK_ERROR",
      "Cannot reach the FieldProof server. Check your connection; " +
      "the upload status of the last file may be uncertain.", 0, true);
  }
  if (res.status === 401) setToken("");
  if (!res.ok && !acceptedFailureStatuses.includes(res.status)) {
    let detail: any = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch { /* non-JSON error */ }
    const { code, message } = friendlyMessage(res.status, detail, hadToken);
    const ra = res.headers.get("Retry-After");
    throw new ApiError(res.status, code, message,
      ra ? parseInt(ra, 10) || null : null);
  }
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? await res.json() : await res.text()) as T;
}

/** Binary variant of req(): same auth, error handling and 401 session
 *  clearing, but returns the raw Blob for downloads (e.g. PDF reports). */
async function reqBlob(path: string, opts: RequestInit = {}): Promise<Blob> {
  const token = await accessToken();
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...opts,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(opts.headers ?? {}),
      },
    });
  } catch (e: any) {
    throw new ApiError(0, "NETWORK_ERROR",
      "Cannot reach the FieldProof server. Check your connection; " +
      "the download may be incomplete.", 0, true);
  }
  if (res.status === 401) setToken("");
  if (!res.ok) {
    let detail: any = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch { /* non-JSON error (e.g. an HTML error page) */ }
    const { code, message } = friendlyMessage(res.status, detail, !!token);
    const ra = res.headers.get("Retry-After");
    throw new ApiError(res.status, code, message,
      ra ? parseInt(ra, 10) || null : null);
  }
  return res.blob();
}

export const api = {
  authConfig: () => req<{ registration_enabled: boolean;
    api_key_auth: boolean; auth0: { enabled: boolean } }>("/auth/config"),
  login: (apiKey: string) =>
    req<{ token: string; expires_in: number }>("/auth/session", {
      method: "POST", body: JSON.stringify({ api_key: apiKey }),
    }),
  loginUser: (email: string, password: string) =>
    req<{ token: string; expires_in: number; user: SessionUser }>(
      "/auth/login", { method: "POST",
        body: JSON.stringify({ email, password }) }),
  register: (full_name: string, email: string, password: string) =>
    req<{ token: string; expires_in: number; user: SessionUser }>(
      "/auth/register", { method: "POST",
        body: JSON.stringify({ full_name, email, password }) }),
  logout: () => req("/auth/logout", { method: "POST" }),
  me: () => req<SessionUser & { permissions: string[] }>("/auth/me"),
  listUsers: () => req<{ users: any[] }>("/auth/users"),
  createUser: (body: { full_name: string; email: string; password: string;
                       role: string }) =>
    req("/auth/users", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: string, body: { full_name?: string; role?: string;
                                  status?: string }) =>
    req(`/auth/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  submitCredentials: (userId: string, details: Record<string, any>) =>
    req(`/auth/users/${userId}/credentials`, { method: "POST",
      body: JSON.stringify({ details }) }),
  listCredentials: () =>
    req<{ credentials: any[] }>("/auth/credentials"),
  decideCredential: (id: string, decision: string, note = "") =>
    req(`/auth/credentials/${id}/decision`, { method: "POST",
      body: JSON.stringify({ decision, note }) }),
  llmKeyStatus: () => req<LlmKeyStatus>("/settings/llm-key"),
  setLlmKey: (apiKey: string) =>
    req<{ stored: boolean; scope: string; hint?: string }>(
      "/settings/llm-key", { method: "PUT",
        body: JSON.stringify({ api_key: apiKey }) }),
  deleteLlmKey: (scope?: "personal" | "deployment") =>
    req<{ removed: boolean; scope: string }>(
      `/settings/llm-key${scope ? `?scope=${scope}` : ""}`,
      { method: "DELETE" }),
  testLlmKey: () =>
    req<{ ok: boolean; source?: string; error?: string;
          model_count?: number; configured_model_available?: boolean }>(
      "/settings/llm-key/test", { method: "POST" }),
  glossary: () => req<{ terms: { id: string; term: string;
                                definition: string }[] }>("/glossary"),
  methodology: (moduleId?: string) => req<MethodologyStatus>(
    moduleId ? `/methodology?module_id=${encodeURIComponent(moduleId)}`
             : "/methodology"),
  surveyModules: () => req<SurveyModuleInfo[]>("/survey-modules"),
  surveyModuleTemplate: (moduleId: string) =>
    req<SurveyModuleTemplate>(
      `/survey-modules/${encodeURIComponent(moduleId)}/template`),
  listProjects: () => req<string[]>("/projects"),
  createProject: (p: ProjectIn) =>
    req("/projects", { method: "POST", body: JSON.stringify(p) }),
  projectMeta: (p: string) => req(`/projects/${encodeURIComponent(p)}`),
  updateProject: (p: string, body: ProjectIn) =>
    req(`/projects/${encodeURIComponent(p)}`, { method: "PUT", body: JSON.stringify(body) }),
  projectFiles: (p: string) => req<FileInfo[]>(`/projects/${encodeURIComponent(p)}/files`),
  readiness: (p: string) => req<ProjectReadiness>(`/projects/${encodeURIComponent(p)}/readiness`),
  projectRuns: (p: string) => req<RunRef[]>(`/projects/${encodeURIComponent(p)}/runs`),
  uploadFile: (p: string, file: File, path?: string,
               mode: "evidence" | "photos" = "evidence") => {
    const fd = new FormData();
    fd.append("file", file, path ?? file.name);
    fd.append("upload_mode", mode);
    return req(`/projects/${encodeURIComponent(p)}/files`, { method: "POST", body: fd });
  },
  deleteFile: (p: string, path: string) =>
    req<{ deleted: string }>(`/projects/${encodeURIComponent(p)}/files`, {
      method: "DELETE",
      body: JSON.stringify({ path, confirm: true }),
    }),
  startRun: (
    p: string,
    offline: boolean,
    acknowledgedManifestSha256?: string,
  ) => {
    const params = new URLSearchParams({ offline: String(offline) });
    if (acknowledgedManifestSha256) {
      params.set("acknowledged_manifest_sha256",
                 acknowledgedManifestSha256);
    }
    return req(`/projects/${encodeURIComponent(p)}/runs?${params}`,
               { method: "POST" });
  },
  runStatus: (id: string) => req<RunStatus>(`/runs/${id}`),
  execution: (id: string, limit = 2000) =>
    req<ExecutionTrace>(`/runs/${encodeURIComponent(id)}/execution?limit=${limit}`),
  findings: (id: string) => req<Finding[]>(`/runs/${id}/findings`),
  mapData: (id: string) => req<MapData>(`/runs/${id}/map`),
  trace: (id: string) => req<TraceData>(`/runs/${id}/trace`),
  compare: (id: string) => req<CompareData>(`/runs/${id}/compare`),
  claims: (id: string) => req<ClaimVerdictPair[]>(`/runs/${id}/claims`),
  claimHistory: (runId: string, claimId: string) =>
    req<ClaimDeliberationHistory>(
      `/runs/${encodeURIComponent(runId)}/claims/${encodeURIComponent(claimId)}/history`,
    ),
  actions: (id: string) => req<ActionItem[]>(`/runs/${id}/actions`),
  updateActionStatus: (
    runId: string,
    findingId: string,
    body: ActionStatusBody,
  ) =>
    req(
      `/runs/${encodeURIComponent(runId)}/actions/${encodeURIComponent(findingId)}/status`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),
  challenges: (id: string) => req<Challenges>(`/runs/${id}/challenges`),
  evidence: (id: string, eid: string) => req(`/runs/${id}/evidence/${eid}`),
  submitApproval: (id: string, body: ApprovalBody) =>
    req(`/runs/${id}/approval`, { method: "POST", body: JSON.stringify(body) }),
  cancelRun: (id: string, reason?: string) =>
    req<{ run_id: string; status: string; already_requested?: boolean }>(
      `/runs/${encodeURIComponent(id)}/cancel`,
      { method: "POST", body: JSON.stringify({ reason: reason ?? "" }) }),
  reaudit: (
    id: string,
    offline: boolean,
    acknowledgedManifestSha256?: string,
  ) => {
    const params = new URLSearchParams({ offline: String(offline) });
    if (acknowledgedManifestSha256) {
      params.set("acknowledged_manifest_sha256",
                 acknowledgedManifestSha256);
    }
    return req(`/runs/${encodeURIComponent(id)}/reaudit?${params}`,
               { method: "POST" });
  },
  report: (id: string) => req<string>(`/runs/${id}/report`),
  reportPdf: (id: string, includePreciseLocations = false) =>
    reqBlob(`/runs/${encodeURIComponent(id)}/report.pdf` +
      `?include_precise_observation_locations=${includePreciseLocations}`),
  evidenceZip: (id: string) =>
    reqBlob(`/runs/${encodeURIComponent(id)}/evidence.zip`),
  reviewWorkbench: (id: string) =>
    req<ReviewWorkbenchData>(`/runs/${id}/review-workbench`),
  submitFindingReview: (id: string, body: FindingReviewIn) =>
    req<{ event: HumanReviewEvent }>(`/runs/${id}/finding-reviews`,
      { method: "POST", body: JSON.stringify(body) }),
  createEvidenceRequest: (id: string, body: EvidenceRequestIn) =>
    req<{ request: EvidenceRequest }>(`/runs/${id}/evidence-requests`,
      { method: "POST", body: JSON.stringify(body) }),
  fulfillEvidenceRequest: (id: string, requestId: string,
                           body: EvidenceRequestFulfilIn) =>
    req<{ request: EvidenceRequest }>(
      `/runs/${id}/evidence-requests/${requestId}/fulfill`,
      { method: "POST", body: JSON.stringify(body) }),
  dashboard: () => req<DashboardData>("/dashboard"),
  reports: (page = 1, pageSize = 25) =>
    req<ReportsPage>(`/reports?page=${page}&page_size=${pageSize}`),
  healthz: () => req<{ ok: boolean; backend: BuildInfo }>("/healthz"),
  readyz: () => req<ReadyInfo>("/readyz", {}, [503]),
  /** URL for an original evidence file in a run's immutable snapshot.
   *  `row` requests a single CSV row / text line preview as JSON. */
  sourceFileUrl: (runId: string, filePath: string, row?: number) => {
    const base = `${BASE}/runs/${encodeURIComponent(runId)}` +
      `/source/${filePath.split("/").map(encodeURIComponent).join("/")}`;
    return row ? `${base}?row=${row}` : base;
  },
  /** Authenticated blob fetch for snapshot source files. */
  sourceFileBlob: (runId: string, filePath: string) =>
    reqBlob(`/runs/${encodeURIComponent(runId)}/source/` +
      filePath.split("/").map(encodeURIComponent).join("/")),
  /** Single CSV row / text line preview from the snapshot (JSON). */
  sourceRowPreview: (runId: string, filePath: string, row: number) =>
    req<Record<string, any>>(`/runs/${encodeURIComponent(runId)}/source/` +
      filePath.split("/").map(encodeURIComponent).join("/") +
      `?row=${row}`),
  // ---- external biodiversity reference data ------------------------------
  bioStatus: () => req<BioStatus>("/biodiversity/status"),
  bioDatasets: () => req<{ datasets: BioDataset[] }>("/biodiversity/datasets"),
  bioRecords: (q: BioQuery) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
    }
    return req<BioQueryResult>(`/biodiversity/records?${p}`);
  },
  bioRecord: (id: string) =>
    req<BioRecord>(`/biodiversity/records/${encodeURIComponent(id)}`),
  bioNbnSearch: (body: BioNbnSearch) =>
    req<BioNbnResult>("/biodiversity/nbn/search",
      { method: "POST", body: JSON.stringify(body) }),
  bioLinkCreate: (body: BioLinkIn) =>
    req<BioLink>("/biodiversity/links",
      { method: "POST", body: JSON.stringify(body) }),
  bioLinks: (q: { project?: string; run_id?: string; record_id?: string } = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v) p.set(k, v);
    }
    return req<{ links: BioLink[] }>(`/biodiversity/links?${p}`);
  },
  bioPermissionDecisions: (
      q: { source_id?: string; record_id?: string; scope?: string } = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v) p.set(k, v);
    }
    return req<{ decisions: BioPermissionDecision[] }>(
      `/biodiversity/permission-decisions?${p}`);
  },
  bioPermissionDecisionCreate: (body: BioPermissionDecisionIn) =>
    req<BioPermissionDecision>("/biodiversity/permission-decisions",
      { method: "POST", body: JSON.stringify(body) }),
  bioExport: (q: BioQuery) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
    }
    return reqBlob(`/biodiversity/export.csv?${p}`);
  },
  bioImport: () =>
    req<{ at: string; db: string }>("/biodiversity/import",
      { method: "POST" }),
  runExternalContext: (runId: string) =>
    req<BioRunContext>(`/runs/${encodeURIComponent(runId)}/external-context`),
};

export interface ProjectIn {
  name: string;
  lat: number;
  lon: number;
  jurisdiction?: string;
  survey_type?: string;
  survey_module_id?: string;
  timezone?: string;
  as_of?: string;
  required_seasons?: string[];
  data_classification?: string;
}

export interface SurveyModuleInfo {
  id: string;
  display_name: string;
  survey_type: string;
  jurisdiction: string;
  timezone: string;
  validation_status: string;
  enabled_for_new_projects: boolean;
  required_files: string[];
  optional_files: string[];
  required_columns: Record<string, string[]>;
  geo_layers: string[];
}

export interface SurveyModuleTemplate {
  module_id: string;
  display_name: string;
  validation_status: string;
  geo_layers: string[];
  tables: {
    kind: string;
    filename: string;
    optional: boolean;
    required_columns: string[];
    columns: Record<string, string[]>;
    headers: string[];
    csv_header_line: string;
  }[];
  note: string;
}

export interface FileInfo {
  path: string;
  bytes: number;
  sha256: string;
  type: string;
}

export type ReadinessStatus = "ready" | "ready_with_warnings" | "blocked";
export type ReadinessCheckStatus = "passed" | "warning" | "blocker";

export interface ReadinessCheck {
  id: string;
  category: string;
  title: string;
  status: ReadinessCheckStatus;
  message: string;
  file?: string | null;
  locator?: string | null;
  action?: string | null;
}

export interface ReadinessDiagnostic {
  file?: string | null;
  row?: number | null;
  field?: string | null;
  status: string;
  message: string;
  correction?: string | null;
}

export interface SpatialPreviewPoint {
  id: string;
  row: number;
  lat: number;
  lon: number;
  species?: string;
  datetime?: string;
}

export interface SpatialPreview {
  points: SpatialPreviewPoint[];
  unplottable: {
    row: number; id: string; lat: string; lon: string;
    message: string; correction?: string;
  }[];
  point_count: number;
  boundary?: any | null;
  boundary_file?: string | null;
}

export interface ProjectReadiness {
  project: string;
  status: ReadinessStatus;
  checked_at: string;
  manifest_sha256: string;
  summary: { passed: number; warnings: number; blockers: number };
  checks: ReadinessCheck[];
  diagnostics?: ReadinessDiagnostic[];
  spatial_preview?: SpatialPreview;
  files: FileInfo[];
}

export interface RunRef {
  /** ID to use for all /runs/{id}/* calls, including approval. */
  api_run_id: string;
  /** Internal ADK run id behind the API job ("" until ingested). */
  run_id: string;
  status: string;
  mode?: "live" | "offline" | null;
  /** When the run record was created (job record or runtime start). */
  created_at?: string | null;
}

export interface ExecutionEvent {
  event_id: string;
  timestamp: string;
  timestamp_ns: number;
  event_type: string;
  actor_type: string;
  actor: string;
  operation_id?: string | null;
  parent_operation_id?: string | null;
  status?: string | null;
  attempt?: number | null;
  duration_ms?: number | null;
  input_sha256?: string | null;
  input_shape?: Record<string, any> | null;
  output_sha256?: string | null;
  output_shape?: Record<string, any> | null;
  error_type?: string | null;
  error_code?: string | null;
  retryable?: boolean | null;
  details?: Record<string, any>;
}

export interface ExecutionOperation {
  operation_id: string;
  name: string;
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  attempts: number;
  retries: number;
  failures: number;
  parent_operation_id?: string | null;
  error_code?: string | null;
  result_shape?: Record<string, any> | null;
}

export interface ExecutionReliability {
  execution_status: "complete" | "partial" | string;
  degraded: boolean;
  degradation_reasons: string[];
  agent_failure_count: number;
  agent_skipped_count?: number;
  tool_failure_count?: number;
  stage_failure_count?: number;
  workflow_failure_count?: number;
  incomplete_stage_count: number;
  incomplete_stages?: Record<string, string>;
  provider_circuit: {
    state: "closed" | "open" | string;
    reason_code?: string | null;
    category?: string | null;
    consecutive_transient_failures?: number;
    total_failures?: number;
    total_successes?: number;
    failure_threshold?: number;
    recovery_policy?: string;
  };
  agent_attempts: number;
  agent_retry_count: number;
  agent_failed_attempts: number;
  error_categories: Record<string, number>;
}

export interface ExecutionTrace {
  run_id: string;
  api_run_id: string;
  mode: "offline" | "live" | string;
  job_status?: string;
  generated_at: string;
  truncated: boolean;
  reliability?: ExecutionReliability;
  summary: {
    event_count: number;
    agent_operations: number;
    agent_attempts: number;
    successful_agents: number;
    failed_agents: number;
    cancelled_agents?: number;
    running_agents: number;
    skipped_agents: number;
    tool_calls: number;
    failed_tool_calls: number;
    retries: number;
    handoffs: number;
    stage_failures: number;
    cancelled_stages?: number;
    agent_duration_ms: number;
    tool_duration_ms: number;
  };
  agents: ExecutionOperation[];
  tools: ExecutionOperation[];
  stages: ExecutionOperation[];
  events: ExecutionEvent[];
}

export interface LlmKeyStatus {
  configured: boolean;
  /** personal | deployment | env | none */
  source: string;
  key_source_detail?: string;
  hint?: string;
  updated_at?: string | null;
  updated_by?: string;
  deployment_configured?: boolean;
  deployment_hint?: string;
  can_manage_deployment?: boolean;
  model?: string;
  env_fallback?: boolean;
}

export interface RunStatus {
  api_run_id?: string;
  run_id: string;
  project?: string;
  finished: boolean;
  error?: string | null;
  awaiting_approval?: boolean;
  approval_message?: string;
  /** True once a cancellation has been requested for this run. */
  cancel_requested?: boolean;
  /** Persisted/live job status: running, cancelling, awaiting_approval,
      finished, failed, cancelled, interrupted. */
  job_status?: string;
  status?: Record<string, string>;
  intake?: string;
  claims?: number;
  findings?: number;
  verdicts?: Record<string, string>;
  approval?: { decision?: string; reviewer?: string };
  /** Per-agent failure records persisted by the backend ({agent, error, attempts}). */
  agent_errors?: Record<string, { agent?: string; error?: string; attempts?: number }>;
  /** True when the audit ran with the scripted offline model. */
  offline?: boolean;
}

/* ---- Evidence Map payload (/runs/{id}/map) ------------------------------ */

export interface GeoJsonFeature {
  type: "Feature";
  geometry: {
    type: string;
    coordinates: any;
  };
  properties: Record<string, any>;
}

export interface FeatureCollection {
  type: "FeatureCollection";
  features: GeoJsonFeature[];
}

export interface FieldProofProvenance {
  layer?: string;
  feature_index?: number;
  source_evidence_id?: string;
  source_file?: string;
  file_sha256?: string;
  source_row?: number | string;
}

export interface UnlocatedObservation {
  id: string;
  reason: string;
  source_file?: string;
  source_row?: number;
  lat?: any;
  lon?: any;
  file_sha256?: string;
}

export interface MapData {
  run_id: string;
  project: string;
  crs: string;
  manifest_sha256: string;
  layers: {
    boundary: FeatureCollection;
    habitats: FeatureCollection;
    planned_route: FeatureCollection;
    survey_tracks: FeatureCollection;
    observations: FeatureCollection;
    coverage_gaps: FeatureCollection;
  };
  unlocated_observations: UnlocatedObservation[];
  related_findings: Finding[];
  warnings: string[];
}

/* ---- Traceability graph (/runs/{id}/trace) ------------------------------ */

export interface TraceNode {
  id: string;
  kind: string;
  label: string;
  [key: string]: any;
}

export interface TraceLink {
  from: string;
  to: string;
  rel: string;
  missing?: boolean;
  [key: string]: any;
}

export interface DanglingRef {
  from: string;
  ref: string;
  rel: string;
  reason?: string;
}

export interface TraceData {
  run_id: string;
  project: string;
  manifest_sha256: string;
  nodes: TraceNode[];
  links: TraceLink[];
  dangling: DanglingRef[];
  stats: Record<string, number>;
}

/* ---- Re-audit comparison (/runs/{id}/compare) --------------------------- */

export interface ActionOutcome {
  finding_id: string;
  message: string;
  action_type: string;
  action_status: string;
  closing_test: string;
  result: string;               // still_open | resolved | unverified | requires_review
  closing_test_result?: string; // passed | failed | not_run
  changed_evidence?: string[];
}

export interface VerdictChange {
  claim: string;
  was: string;
  now: string;
  evidence?: string[];
  disputed?: boolean;
  human_review_required?: boolean;
}

export type FindingOutcome =
  "resolved" | "still_open" | "new" | "requires_review" | "unverified"
  | "not_applicable";

export interface FindingDiff {
  finding_id: string;
  outcome: FindingOutcome | string;
  node: string;
  rule: string;
  subject: string;
  severity: string;
  message: string;
  previous_run: string | null;
  current_run: string | null;
  previous_finding: Finding | null;
  current_finding: Finding | null;
  evidence: string[];
  changed_evidence_files: string[];
  action_type: string;
  action_status: string;
  closing_test: string;
  closing_test_check?: string;
  closing_test_status?: string;
  closing_test_result?: string;
  closing_test_basis?: string;
  reason: string;
  link_run?: string;
  link_finding?: string;
}

export interface ChangedFileDetail {
  filename: string;
  change_type: "added" | "modified" | "removed" | string;
  previous_sha256: string | null;
  current_sha256: string | null;
  previous_bytes: number | null;
  current_bytes: number | null;
}

export interface RunDescriptor {
  run_id: string;
  api_run_id: string;
  decision: string;
  decided_at: string | null;
  manifest_sha256: string | null;
  mode: string;
}

export interface ComparisonBaseline {
  previous: RunDescriptor;
  current: RunDescriptor;
}

export interface RunComparison {
  previous_run: string;
  previous_decision: string;
  resolved: string[];
  still_open: string[];
  new: string[];
  unverified: string[];
  requires_review: string[];
  not_applicable?: string[];
  disputed: string[];
  changed_files: string[];
  changed_file_details?: ChangedFileDetail[];
  verdict_changes: VerdictChange[];
  action_outcomes: ActionOutcome[];
  finding_diffs?: FindingDiff[];
  baseline?: ComparisonBaseline;
}

export interface CompareData {
  run_id: string;
  project: string;
  has_comparison: boolean;
  comparison: RunComparison | Record<string, never>;
}

export interface Finding {
  id: string;
  node: string;
  rule: string;
  rule_title?: string;
  subject: string;
  severity: string;
  status: string;
  message: string;
  evidence: string[];
}

export interface ClaimVerdictPair {
  claim: {
    claim_id: string;
    quote: string;
    page?: number;
    source_locator?: string;
    source_file_id?: string;
    start_offset?: number;
    end_offset?: number;
    type: string;
    species_group?: string;
  };
  verdict: {
    verdict: string;
    reasoning?: string;
    evidence_for?: string[];
    evidence_against?: string[];
    missing?: string[];
    safer_wording?: string;
    disputed?: boolean;
    human_review_required?: boolean;
  };
}

export interface ClaimRevision {
  revision_id: string;
  run_id: string;
  claim_id: string;
  version: number;
  round: number;
  actor: string;
  assessment_status: string;
  proposed_verdict?: string | null;
  final_verdict: string;
  proposed_reasoning?: string;
  final_reasoning?: string;
  evidence_for: string[];
  evidence_against: string[];
  missing: string[];
  safer_wording?: string;
  evidence_ids: string[];
  guardrail_events: {
    rule?: string;
    proposed_verdict?: string;
    final_verdict?: string;
    status?: string;
    event_id?: string;
  }[];
  timestamp: string;
}

export interface ClaimDeliberationEvent {
  event_id: string;
  run_id?: string;
  claim_id: string;
  actor: string;
  round: number;
  result: string;
  question?: string;
  challenge_reason?: string;
  evidence_ids?: string[];
  invalid_evidence_ids?: string[];
  timestamp?: string;
  legacy_record?: boolean;
}

export interface ClaimEvidenceLineage {
  evidence_id: string;
  source_run_id: string;
  relationships: string[];
  exists: boolean;
  source_file?: string | null;
  source_row?: number | string | null;
  source_page?: number | null;
  sha256?: string | null;
}

export interface ClaimDeliberationTimelineEvent {
  timeline_id: string;
  event_type: "assessment" | "adversarial_review" | "human_review"
    | "evidence_request" | "remediation_progress" | string;
  timestamp?: string;
  actor?: string;
  round?: number;
  version?: number;
  status?: string;
  proposed_verdict?: string | null;
  final_verdict?: string;
  reasoning?: string;
  question?: string;
  reason_code?: string;
  actor_role?: string;
  rationale?: string;
  note?: string;
  finding_id?: string;
  request_id?: string;
  evidence_ids?: string[];
  invalid_evidence_ids?: string[];
  guardrail_events?: ClaimRevision["guardrail_events"];
  legacy_record?: boolean;
}

export interface ClaimDeliberationHistory {
  run_id: string;
  claim: ClaimVerdictPair["claim"];
  current_verdict: ClaimVerdictPair["verdict"];
  current_review_status?: string | null;
  revisions: ClaimRevision[];
  adversarial_events: ClaimDeliberationEvent[];
  legacy_challenges: {
    claim_id: string;
    round: number;
    question?: string;
    evidence_ids?: string[];
    challenge_reason?: string;
  }[];
  human_reviews: HumanReviewEvent[];
  related_findings: Finding[];
  evidence_requests: EvidenceRequest[];
  evidence_request_events: {
    event_id: string;
    request_id: string;
    event: string;
    timestamp: string;
    evidence_ids?: string[];
    submission_run_id?: string;
    note?: string;
  }[];
  remediation_actions: (ActionItem & { tracking?: Record<string, any> })[];
  remediation_events: Record<string, any>[];
  timeline: ClaimDeliberationTimelineEvent[];
  evidence_lineage: ClaimEvidenceLineage[];
  history_complete: boolean;
  human_review_access: boolean;
  evidence_request_access: boolean;
  remediation_access: boolean;
}

export interface ActionItem {
  finding_id: string;
  type: string;
  priority: string;
  description: string;
  depends_on?: string[];
  earliest_date?: string;
  closing_test?: string;
  /** AI-proposed status — always "proposed" for generated actions; a model
   *  cannot certify that remediation was carried out. */
  status?: string;
  /** Latest human-recorded remediation progress. */
  tracking_status?: string;
  tracking_reviewer?: string | null;
  tracking_note?: string | null;
  tracking_timestamp?: string | null;
  tracking_evidence_ids?: string[];
}

export interface ActionStatusBody {
  status: "in_progress" | "awaiting_reaudit";
  reviewer?: string;
  note: string;
  evidence_ids: string[];
  acknowledge: boolean;
}

export interface Challenges {
  challenges: { claim_id: string; round: number; question: string;
               evidence_ids: string[]; challenge_reason: string }[];
  reviews: { claim_id: string; round: number; result: string }[];
  review_status: Record<string, string>;
}

export interface ApprovalBody {
  decision: string;
  reviewer?: string;
  comment?: string;
  acknowledge: boolean;
}

/* ---- Human review workbench (/runs/{id}/review-workbench) ---------------- */

export type ReviewDecision = "confirm" | "dispute" | "not_applicable" | "resolve";

export interface FindingReviewIn {
  finding_id: string;
  decision: ReviewDecision;
  /** Optional — ignored for authenticated sessions; the server derives
   *  reviewer identity from the session token. */
  reviewer?: string;
  declared_role?: string;
  rationale?: string;
  evidence_ids?: string[];
  acknowledge: boolean;
}

export interface HumanReviewEvent {
  event_id: string;
  finding_id: string;
  run_id: string;
  reviewer: string;
  declared_role: string;
  actor_id?: string;
  actor_role?: string;
  credentials_status?: string;
  decision: ReviewDecision | string;
  rationale: string;
  evidence_ids: string[];
  timestamp: string;
  evidence_manifest_sha256?: string;
}

export type EvidenceRequestType =
  "supply_documentation" | "correct_record" | "provide_clarification"
  | "additional_survey" | "other";

export interface EvidenceRequest {
  id: string;
  run_id?: string;
  finding_id: string;
  request_type: EvidenceRequestType | string;
  description: string;
  requested_item?: string;
  instructions?: string;
  requested_from?: string;
  due_date?: string;
  reviewer: string;
  created_at: string;
  status: "open" | "fulfilled" | string;
  submission_run_id?: string;
  submission_api_run_id?: string;
  evidence_ids?: string[];
  fulfilled_by?: string;
  fulfil_note?: string;
  fulfilled_at?: string;
  events?: EvidenceRequestEvent[];
}

export interface EvidenceRequestEvent {
  event_id: string;
  request_id: string;
  event: string;               // created | fulfilled
  run_id?: string;
  reviewer?: string;
  note?: string;
  submission_run_id?: string;
  evidence_ids?: string[];
  timestamp: string;
}

export interface EvidenceRequestIn {
  finding_id: string;
  request_type: EvidenceRequestType;
  description: string;
  requested_from?: string;
  due_date?: string;
  reviewer?: string;
}

export interface EvidenceRequestFulfilIn {
  submission_run_id: string;
  evidence_ids: string[];
  reviewer?: string;
  note: string;
}

export interface ReviewSummary {
  awaiting_review: number;
  confirmed: number;
  disputed: number;
  not_applicable: number;
  resolved: number;
  evidence_requests_open: number;
  comparison_requires_review: number;
}

export interface ReviewWorkbenchData {
  run_id: string;
  project: string;
  locked: boolean;
  approval: { decision?: string; reviewer?: string };
  findings: Finding[];
  actions: ActionItem[];
  claims: ClaimVerdictPair[];
  latest_reviews: Record<string, HumanReviewEvent>;
  review_events: HumanReviewEvent[];
  evidence_requests: EvidenceRequest[];
  dispositions: Record<string, any>;
  has_comparison: boolean;
  comparison: RunComparison | Record<string, never>;
  baseline?: ComparisonBaseline;
  pending_comparison: FindingDiff[];
  claims_requiring_review: string[];
  summary: ReviewSummary;
  evidence_manifest_sha256: string;
}

/* ---- Audit overview dashboard (/dashboard) ------------------------------ */

export interface DashboardRun {
  api_run_id: string;
  run_id: string;
  project?: string;
  status: string;
  mode: "live" | "offline" | string;
  decision?: string | null;
  started_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  finished_at?: string | null;
  manifest_sha256?: string;
  approval_timestamp?: string | null;
  findings: number;
  claims: number;
  severity_counts: Record<string, number>;
  verdict_counts?: Record<string, number>;
  action_counts?: {
    total: number;
    proposed: number;
    in_progress: number;
    awaiting_reaudit: number;
  };
  pending_reviews?: number;
  open_evidence_requests?: number;
}

export interface DashboardProject {
  id: string;
  name: string;
  lat?: number | null;
  lon?: number | null;
  survey_type: string;
  jurisdiction: string;
  data_classification: string;
  is_demo: boolean;
  demo_scenario?: string;
  run_count: number;
  latest_run: DashboardRun | null;
  /** Latest finished/decided run — the one aggregate metrics describe. */
  latest_completed_run?: DashboardRun | null;
  latest_approved_run?: DashboardRun | null;
  /** All of this project's runs paused at the approval step. */
  awaiting_approval_runs?: DashboardRun[];
}

export type ClaimVerdictType =
  "supported" | "partly_supported" | "not_supported" |
  "contradicted" | "cannot_assess";

export interface DashboardData {
  generated_at: string;
  summary: {
    projects: number;
    demo_projects: number;
    total_audits: number;
    completed_audits: number;
    awaiting_approval: number;
    failed_audits: number;
    latest_findings: number;
    pending_reviews: number;
    open_evidence_requests: number;
    severity_counts: Record<string, number>;
    claim_verdict_counts: Record<ClaimVerdictType, number>;
    remediation_counts: {
      total: number;
      proposed: number;
      in_progress: number;
      awaiting_reaudit: number;
    };
    pending_reaudits: number;
  };
  projects: DashboardProject[];
  recent_runs: DashboardRun[];
  latest_approved_report: (DashboardRun & { project_name: string }) | null;
  pending_reaudit_projects: Array<{
    project: string;
    project_name: string;
    api_run_id: string;
    run_id: string;
    audited_manifest_sha256: string;
    current_manifest_sha256: string;
  }>;
}

/* ---- Report archive (/reports) ------------------------------------------- */

export interface ReportRun extends DashboardRun {
  project: string;
  project_name: string;
  is_demo: boolean;
  demo_scenario?: string;
}

export interface ReportsPage {
  generated_at: string;
  items: ReportRun[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MethodologyStatus {
  name: string;
  jurisdiction: string;
  survey_type: string;
  product_role: string;
  verification_status: string;
  professionally_verified?: boolean;
  verification?: {
    verified: boolean;
    status: string;
    rulebook_sha256: string | null;
    problems: string[];
    reviewer_name: string | null;
    professional_registration: string | null;
    verified_at: string | null;
    signoff_ref: string | null;
    review_decision: string | null;
  };
  guidance: {
    organization: string;
    document: string;
    edition: string;
    amendment_date: string;
  };
  limitation: string;
}

export interface BuildInfo {
  version?: string;
  build_sha?: string;
  build_time?: string;
}

export interface ReadyInfo {
  ready: boolean;
  checks: Record<string, { ok: boolean; detail: string }>;
  backend?: BuildInfo;
}

// ---- external biodiversity reference data ---------------------------------

export interface BioStatus {
  available: boolean;
  provider?: string;
  remote?: boolean;
  db_path: string;
  data_dir: string;
  datasets: number;
  records: number;
  preview_records: number;
  packaged_fallback: boolean;
  seeded?: boolean;
  nbn_enabled?: boolean;
  message: string;
}

export interface BioDataset {
  source_id: string;
  title: string;
  provider: string;
  organism_groups: string[];
  data_kind?: string;
  period?: string;
  format?: string;
  access_mode?: string;
  licence?: string;
  licence_url?: string;
  attribution?: string;
  landing_url?: string;
  download_url?: string;
  caveats: string[];
  record_count: number;
  preview_records: number;
  licence_class?: string;
  access_status?: string;
  access_permission_ref?: string;
  requires_permission?: boolean;
  commercial_use_allowed?: boolean;
  sensitive_location_policy?: string;
  quality_status?: string;
}

export interface BioRecord {
  record_id: string;
  source_id: string;
  source_record_id?: string;
  source_provider?: string;
  dataset_title?: string;
  record_kind?: string;
  taxon_group?: string;
  scientific_name?: string;
  common_name?: string;
  event_date?: string;
  event_date_start?: string;
  event_date_end?: string;
  occurrence_status?: string;
  basis_of_record?: string;
  verification_status?: string;
  quantity?: number;
  quantity_type?: string;
  spatial_resolution_m?: number;
  grid_reference?: string;
  record_confidentiality?: string;
  access_permission_ref?: string;
  commercial_use_allowed?: string;
  dataset_commercial_use_allowed?: string;
  commercial_use_provenance?: string;
  data_limitations?: string;
  latitude?: number;
  longitude?: number;
  coordinate_uncertainty_m?: number;
  licence?: string;
  licence_url?: string;
  attribution?: string;
  dataset_url?: string;
  record_url?: string;
  distance_km?: number;
  licence_class?: string;
  is_preview_record?: boolean;
  not_project_survey_evidence?: boolean;
  location_redacted?: boolean;
  raw_properties?: Record<string, any>;
}

export interface BioQuery {
  scientific_name?: string;
  taxon_group?: string;
  source_id?: string;
  source_provider?: string;
  record_kind?: string;
  verification_status?: string;
  spatial_resolution_m?: number;
  lat?: number;
  lon?: number;
  radius_km?: number;
  date_from?: string;
  date_to?: string;
  occurrence_status?: string;
  include_preview?: boolean;
  limit?: number;
  offset?: number;
}

export interface BioQueryResult {
  records: BioRecord[];
  count: number;
  total: number;
  limit: number;
  offset: number;
  filters?: Record<string, any>;
  error?: string;
}

export interface BioNbnSearch {
  lat: number;
  lon: number;
  radius_km?: number;
  scientific_name?: string;
  event_date_from?: string;
  event_date_to?: string;
  limit?: number;
}

export interface BioNbnResult {
  records: BioRecord[];
  count: number;
  total_reported?: number;
  truncated?: boolean;
  disclaimer: string;
  retrieved_at: string;
}

export interface BioLinkIn {
  record_id: string;
  project?: string;
  run_id?: string;
  note?: string;
  query_context?: Record<string, any>;
}

export interface BioLink {
  link_id: string;
  record_id: string;
  project?: string;
  run_id?: string;
  note?: string;
  query_context: Record<string, any>;
  created_by?: string;
  created_at: string;
}

export interface BioPermissionDecisionIn {
  source_id: string;
  record_id: string;
  decision: "grant" | "deny";
  scope?: string;
  licence?: string;
  reference?: string;
  evidence?: string;
  expires_at?: string;
}

export interface BioPermissionDecision extends BioPermissionDecisionIn {
  decision_id: string;
  decided_by?: string;
  decided_at: string;
}

export interface BioRunContext {
  kind: string;
  captured_at: string;
  db: { path: string; sha256: string; bytes: number };
  project_centre?: { lat: number; lon: number } | null;
  species_queried: string[];
  filters: Record<string, any>;
  datasets_used: string[];
  external_context_ids: string[];
  records_matched: number;
  species_match_counts?: Record<string, number>;
  status: string;
  limitations: string[];
}
