// Thin API client for the FieldProof FastAPI backend. No business logic here —
// the backend owns all audit state; this only transports it.

const BASE = (import.meta as any).env?.VITE_API_URL ?? "/api";
// Bearer token minted by POST /auth/session. The shared API key itself is
// never stored in or shipped with the frontend bundle.
const TOKEN_KEY = "fp_token";

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? "";
}
export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function req<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  const token = getToken();
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      ...(opts.body && !(opts.body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers ?? {}),
    },
  });
  if (res.status === 401) setToken("");
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch { /* non-JSON error */ }
    throw new Error(`${res.status}: ${detail}`);
  }
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? await res.json() : await res.text()) as T;
}

export const api = {
  login: (apiKey: string) =>
    req<{ token: string; expires_in: number }>("/auth/session", {
      method: "POST", body: JSON.stringify({ api_key: apiKey }),
    }),
  listProjects: () => req<string[]>("/projects"),
  createProject: (p: ProjectIn) =>
    req("/projects", { method: "POST", body: JSON.stringify(p) }),
  projectMeta: (p: string) => req(`/projects/${p}`),
  projectFiles: (p: string) => req<FileInfo[]>(`/projects/${p}/files`),
  projectRuns: (p: string) => req<RunRef[]>(`/projects/${p}/runs`),
  uploadFile: (p: string, file: File, path?: string) => {
    const fd = new FormData();
    fd.append("file", file, path ?? file.name);
    return req(`/projects/${p}/files`, { method: "POST", body: fd });
  },
  startRun: (p: string, offline: boolean) =>
    req(`/projects/${p}/runs?offline=${offline}`, { method: "POST" }),
  runStatus: (id: string) => req<RunStatus>(`/runs/${id}`),
  findings: (id: string) => req<Finding[]>(`/runs/${id}/findings`),
  claims: (id: string) => req<ClaimVerdictPair[]>(`/runs/${id}/claims`),
  actions: (id: string) => req<ActionItem[]>(`/runs/${id}/actions`),
  challenges: (id: string) => req<Challenges>(`/runs/${id}/challenges`),
  evidence: (id: string, eid: string) => req(`/runs/${id}/evidence/${eid}`),
  submitApproval: (id: string, body: ApprovalBody) =>
    req(`/runs/${id}/approval`, { method: "POST", body: JSON.stringify(body) }),
  reaudit: (id: string, offline: boolean) =>
    req(`/runs/${id}/reaudit?offline=${offline}`, { method: "POST" }),
  report: (id: string) => req<string>(`/runs/${id}/report`),
};

export interface ProjectIn {
  name: string;
  lat: number;
  lon: number;
  jurisdiction?: string;
  survey_type?: string;
  timezone?: string;
  as_of?: string;
  required_seasons?: string[];
  data_classification?: string;
}

export interface FileInfo {
  path: string;
  bytes: number;
  sha256: string;
  type: string;
}

export interface RunRef {
  /** ID to use for all /runs/{id}/* calls, including approval. */
  api_run_id: string;
  /** Internal ADK run id behind the API job ("" until ingested). */
  run_id: string;
  status: string;
}

export interface RunStatus {
  api_run_id?: string;
  run_id: string;
  project?: string;
  finished: boolean;
  error?: string | null;
  awaiting_approval?: boolean;
  approval_message?: string;
  status?: Record<string, string>;
  intake?: string;
  claims?: number;
  findings?: number;
  verdicts?: Record<string, string>;
  approval?: { decision?: string; reviewer?: string };
}

export interface Finding {
  id: string;
  node: string;
  rule: string;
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

export interface ActionItem {
  finding_id: string;
  type: string;
  priority: string;
  description: string;
  depends_on?: string[];
  earliest_date?: string;
  closing_test?: string;
  status?: string;
}

export interface Challenges {
  challenges: { claim_id: string; round: number; question: string;
               evidence_ids: string[]; challenge_reason: string }[];
  reviews: { claim_id: string; round: number; result: string }[];
  review_status: Record<string, string>;
}

export interface ApprovalBody {
  decision: string;
  reviewer: string;
  comment?: string;
  acknowledge: boolean;
}
