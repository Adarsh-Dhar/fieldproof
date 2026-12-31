import { useCallback, useEffect, useState } from "react";
import {
  api, ApiError, type LlmKeyStatus, type SessionUser,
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

const ROLES = ["read_only_auditor", "ecologist_reviewer",
               "project_manager", "administrator"];
const USER_STATUSES = ["active", "suspended", "disabled"];

interface Me extends SessionUser { permissions: string[] }

/** Settings: profile, professional credentials and — for administrators —
 *  user management. All actions go through the existing /auth endpoints;
 *  the backend enforces permissions regardless of what this page shows. */
export default function Settings() {
  const { user: authUser } = useAuth();
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      setMe(await api.me());
    } catch (e) {
      // Service-key sessions have no user profile — not an error here.
      setMe(authUser ? { ...authUser, permissions: [] } : null);
      if (e instanceof ApiError && e.status !== 401) {
        setErr(e.message);
      }
    } finally {
      setLoading(false);
    }
  }, [authUser]);

  useEffect(() => { load(); }, [load]);

  const isAdmin = !!me && (me.role === "administrator" ||
    (me.permissions ?? []).includes("users.manage"));

  return (
    <div>
      <PageHeader title="Settings"
        subtitle="Profile, professional credentials and account administration." />
      {loading && <LoadingState />}
      {err && <ErrorState message={err} onRetry={load} />}
      {me && (
        <>
          <ProfileCard me={me} />
          {(me.permissions ?? []).includes("audits.run") &&
            <LlmKeyCard me={me} />}
          <CredentialsCard me={me} isAdmin={isAdmin} />
          {isAdmin && <UsersCard />}
        </>
      )}
      {!loading && !me && !err && (
        <Card><EmptyState title="No signed-in account"
          message="Sign in with a FieldProof account to manage profile and credentials." /></Card>
      )}
    </div>
  );
}

/** BYOK Gemini credential for live audits. The key is stored encrypted on
 *  the server and never displayed again — only a last-4 hint. */
function LlmKeyCard({ me }: { me: Me }) {
  const [status, setStatus] = useState<LlmKeyStatus | null>(null);
  const [key, setKey] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "test" | "delete">("");

  const load = useCallback(() => {
    api.llmKeyStatus().then(setStatus).catch(() => setStatus(null));
  }, []);
  useEffect(load, [load]);

  async function remove() {
    setBusy("delete"); setErr(""); setMsg("");
    try {
      await api.deleteLlmKey(
        status?.source === "deployment" ? "deployment" : "personal");
      setMsg("API key removed."); load();
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex?.message ?? ex));
    } finally { setBusy(""); }
  }

  const sourceLabel = !status?.configured ? "Not configured"
    : status.source === "personal" ? "Your personal key"
    : status.source === "deployment" ? "Deployment key"
    : "Server environment (GOOGLE_API_KEY)";

  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy("save"); setErr(""); setMsg("");
    try {
      await api.setLlmKey(key);
      setKey(""); setMsg("API key saved."); load();
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex?.message ?? ex));
    } finally { setBusy(""); }
  }

  async function test() {
    setBusy("test"); setErr(""); setMsg("");
    try {
      const r = await api.testLlmKey();
      setMsg(r.ok
        ? `Connection OK (${r.model_count ?? 0} models visible` +
          `${r.configured_model_available === false
            ? `; note: ${status?.model ?? "configured model"} not listed`
            : ""}).`
        : `Connection failed: ${r.error ?? "unknown error"}`);
      if (!r.ok) setErr(`Connection failed: ${r.error ?? "unknown error"}`);
    } catch (ex: any) {
      setErr(ex instanceof ApiError ? ex.message : String(ex?.message ?? ex));
    } finally { setBusy(""); }
  }

  return (
    <Card title="AI provider key (BYOK)">
      <p className="hint">
        Live audits call the Gemini API with a key you control. Paste a
        Gemini API key from{" "}
        <a href="https://aistudio.google.com/apikey" target="_blank"
           rel="noreferrer">Google AI Studio</a> — it is stored encrypted
        and never shown again. Offline (scripted) audits need no key.
      </p>
      {status && (
        <p>
          Status: <strong>{sourceLabel}</strong>
          {status.hint && <span className="hint"> ({status.hint}
            {status.updated_by ? ` · set by ${status.updated_by}` : ""}
            {status.updated_at ? ` · ${String(status.updated_at).slice(0, 10)}` : ""})</span>}
        </p>
      )}
      <form onSubmit={save}>
        <label>Gemini API key
          <Input type="password" autoComplete="off" value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={status?.configured
              ? "Enter a new key to replace the stored one"
              : "AIza… or your Gemini API key"} />
        </label>
        {err && <p className="error">{err}</p>}
        {msg && <p className="ok">{msg}</p>}
        <div className="row">
          <Button disabled={busy !== "" || key.trim().length < 20}>
            {busy === "save" ? "Saving…" : "Save key"}</Button>
          <Button type="button" variant="secondary" disabled={busy !== ""}
            onClick={test}>
            {busy === "test" ? "Testing…" : "Test connection"}</Button>
          {status?.configured && status?.source !== "env" && (
            <Button type="button" variant="ghost" disabled={busy !== ""}
              onClick={remove}>
              {busy === "delete" ? "Removing…" : "Remove key"}</Button>
          )}
        </div>
      </form>
      {status?.can_manage_deployment && status?.deployment_configured && (
        <p className="hint">
          Deployment fallback{status.deployment_hint
            ? ` (${status.deployment_hint})` : ""} is also configured —
          used when a user has no personal key.
          {" "}<button type="button" className="link"
            onClick={async () => {
              setBusy("delete"); setErr("");
              try { await api.deleteLlmKey("deployment"); load(); }
              catch (ex: any) {
                setErr(ex instanceof ApiError ? ex.message
                  : String(ex?.message ?? ex));
              } finally { setBusy(""); }
            }}>Remove deployment key</button>
        </p>
      )}
      <p className="hint">Model: <code>{status?.model ?? "—"}</code>
        {me.user_id ? ` · saved for ${me.email || me.user_id}` : ""}</p>
    </Card>
  );
}

function ProfileCard({ me }: { me: Me }) {
  return (
    <Card title="Profile">
      <dl className="meta">
        <dt>Name</dt><dd>{me.full_name}</dd>
        <dt>Email</dt><dd>{me.email}</dd>
        <dt>Role</dt><dd>{me.role.replace(/_/g, " ")}</dd>
        <dt>Status</dt><dd>{me.status}</dd>
        <dt>Credentials</dt>
        <dd>{(me.credentials_status ?? "unverified").replace(/_/g, " ")}</dd>
      </dl>
      <p className="hint">Profile details are managed by your
        administrator. Application role is separate from verified
        professional credentials.</p>
    </Card>
  );
}

function CredentialsCard({ me, isAdmin }: { me: Me; isAdmin: boolean }) {
  const [details, setDetails] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [creds, setCreds] = useState<any[] | null>(null);

  const loadCreds = useCallback(() => {
    api.listCredentials().then((r) => setCreds(r.credentials))
      .catch(() => setCreds([]));
  }, []);
  useEffect(loadCreds, [loadCreds]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr(""); setMsg("");
    try {
      let parsed: Record<string, any> = {};
      try { parsed = JSON.parse(details || "{}"); }
      catch { parsed = { notes: details }; }
      await api.submitCredentials(me.user_id, parsed);
      setMsg("Credential details submitted for administrator review.");
      setDetails("");
      loadCreds();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    } finally {
      setBusy(false);
    }
  }

  const isReviewer = me.role === "ecologist_reviewer";

  return (
    <Card title="Professional credentials">
      <p className="hint">Submit qualification details for verification.
        Review decisions additionally require verified credentials when the
        deployment enforces credential checks.</p>
      {isReviewer ? (
        <form onSubmit={submit}>
          <label>Credential details (JSON or free text)
            <textarea rows={3} value={details}
              onChange={(e) => setDetails(e.target.value)}
              placeholder='{"body": "CIEEM", "level": "Member"}' />
          </label>
          {err && <p className="error">{err}</p>}
          {msg && <p className="ok">{msg}</p>}
          <Button disabled={busy}>{busy ? "Submitting…" : "Submit for verification"}</Button>
        </form>
      ) : (
        <p className="hint">Only ecologist reviewer accounts submit
          credentials — your role does not hold professional
          qualifications to verify.</p>
      )}
      {creds && creds.length > 0 && (
        <table>
          <thead>
            <tr><th>Submitted</th><th>Status</th><th>Details</th>
                <th>Verification</th>{isAdmin && <th></th>}</tr>
          </thead>
          <tbody>
            {creds.map((c) => (
              <CredentialRow key={c.credential_id ?? c.id} cred={c}
                             isAdmin={isAdmin} onDone={loadCreds} />
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

/** Human-readable label for an arbitrary credential detail key. */
function detailLabel(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : key;
}

function detailValue(v: any): string {
  if (v == null || v === "") return "—";
  if (typeof v === "string" || typeof v === "number"
      || typeof v === "boolean") return String(v);
  try { return JSON.stringify(v); } catch { return String(v); }
}

/** Structured renderer for the free-form `details` payload a reviewer
 *  submits: plain text, arrays and nested objects are all displayed
 *  safely — nothing is truncated into raw JSON blobs. */
export function CredentialDetails({ details }: { details: any }) {
  if (details == null || details === "") {
    return <span className="hint">No details recorded.</span>;
  }
  if (typeof details === "string") return <span>{details}</span>;
  if (Array.isArray(details)) {
    if (!details.length) return <span className="hint">Empty list.</span>;
    return (
      <ul className="plain">
        {details.map((v, i) => <li key={i}>{detailValue(v)}</li>)}
      </ul>
    );
  }
  if (typeof details === "object") {
    const entries = Object.entries(details);
    if (!entries.length) {
      return <span className="hint">No details recorded.</span>;
    }
    return (
      <dl className="meta">
        {entries.map(([k, v]) => (
          <span key={k} style={{ display: "contents" }}>
            <dt>{detailLabel(k)}</dt>
            <dd>{detailValue(v)}</dd>
          </span>
        ))}
      </dl>
    );
  }
  return <span>{detailValue(details)}</span>;
}

function CredentialRow({ cred, isAdmin, onDone }: {
  cred: any; isAdmin: boolean; onDone: () => void;
}) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<"verified" | "rejected" | null>(null);
  const [note, setNote] = useState("");
  const id = cred.credential_id ?? cred.id;
  const status = cred.status ?? "submitted";
  const details = cred.details ?? cred.submission ?? cred;
  const verifiedBy = cred.verified_by || cred.decided_by || "";
  const verifiedAt = cred.verified_at || cred.decided_at || "";
  const decisionNote = cred.decision_note || cred.note || "";

  async function confirmDecision() {
    if (!pending) return;
    setBusy(true); setErr("");
    try {
      await api.decideCredential(id, pending, note);
      setPending(null); setNote("");
      onDone();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr>
      <td>{cred.submitted_at ?? cred.created_at ?? "—"}</td>
      <td><Badge tone={status === "verified" ? "success"
        : status === "rejected" || status === "expired" ? "danger"
        : status === "submitted" ? "warning" : "neutral"}>
        {String(status).replace(/_/g, " ")}</Badge></td>
      <td><CredentialDetails details={details} /></td>
      <td>
        {verifiedAt || verifiedBy || decisionNote ? (
          <dl className="meta">
            {verifiedBy && <><dt>Verified by</dt><dd>{verifiedBy}</dd></>}
            {verifiedAt && <><dt>Verified</dt><dd>{verifiedAt}</dd></>}
            {decisionNote && <><dt>Note</dt><dd>{decisionNote}</dd></>}
          </dl>
        ) : <span className="hint">Not yet reviewed</span>}
      </td>
      {isAdmin && (
        <td>
          {status !== "verified" &&
            <Button size="sm" variant="secondary"
              onClick={() => { setPending("verified"); setNote(""); setErr(""); }}>
              Verify</Button>}{" "}
          {status !== "rejected" &&
            <Button size="sm" variant="ghost"
              onClick={() => { setPending("rejected"); setNote(""); setErr(""); }}>
              Reject</Button>}
          {err && !pending && <span className="error"> {err}</span>}
          <Modal open={pending !== null}
            onClose={() => { if (!busy) setPending(null); }}
            title={pending === "verified"
              ? "Verify credential" : "Reject credential"}
            footer={<>
              <Button variant="secondary" disabled={busy}
                onClick={() => setPending(null)}>Cancel</Button>
              <Button variant={pending === "rejected" ? "danger" : "primary"}
                disabled={busy} onClick={confirmDecision}>
                {busy ? "Saving…"
                  : pending === "verified" ? "Confirm verification"
                  : "Confirm rejection"}
              </Button>
            </>}>
            <p>
              {pending === "verified"
                ? "Record that you verified this professional credential. " +
                  "This updates the reviewer's credential status."
                : "Record that you rejected this credential submission."}
            </p>
            <label>Decision note (optional)
              <textarea rows={3} value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Reason or reference for this decision…" />
            </label>
            {err && <p className="error">{err}</p>}
          </Modal>
        </td>
      )}
    </tr>
  );
}

function UsersCard() {
  const [users, setUsers] = useState<any[] | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ full_name: "", email: "",
    password: "", role: "read_only_auditor" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => {
    api.listUsers().then((r) => setUsers(r.users))
      .catch((e) => setErr(e?.message ?? String(e)));
  }, []);
  useEffect(load, [load]);

  async function create(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr(""); setMsg("");
    try {
      await api.createUser(form);
      setMsg(`User ${form.email} created.`);
      setForm({ full_name: "", email: "", password: "",
        role: "read_only_auditor" });
      load();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(u: any, status: string) {
    setErr("");
    try {
      await api.updateUser(u.user_id ?? u.id, { status });
      load();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    }
  }

  return (
    <Card title="User management">
      <p className="hint">Administrators assign roles and account status.
        New accounts start as read-only auditors.</p>
      {err && <p className="error">{err}</p>}
      {msg && <p className="ok">{msg}</p>}
      {users && users.length > 0 && (
        <table>
          <thead>
            <tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Credentials</th><th></th></tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const uid = u.user_id ?? u.id;
              return (
                <tr key={uid}>
                  <td>{u.full_name}</td>
                  <td>{u.email}</td>
                  <td>{String(u.role ?? "").replace(/_/g, " ")}</td>
                  <td>{String(u.status ?? "").replace(/_/g, " ")}</td>
                  <td>{String(u.credentials_status ?? "unverified").replace(/_/g, " ")}</td>
                  <td>
                    {u.status !== "suspended" &&
                      <Button size="sm" variant="ghost"
                        onClick={() => setStatus(u, "suspended")}>Suspend</Button>}
                    {u.status === "suspended" &&
                      <Button size="sm" variant="secondary"
                        onClick={() => setStatus(u, "active")}>Reactivate</Button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <h3>Create user</h3>
      <form onSubmit={create}>
        <div className="row">
          <label>Full name
            <Input required value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </label>
          <label>Email
            <Input required type="email" value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
        </div>
        <div className="row">
          <label>Password <span className="hint">(min 12 characters)</span>
            <Input required type="password" minLength={12} value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </label>
          <label>Role
            <Select value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {ROLES.map((r) => <option key={r} value={r}>{r.replace(/_/g, " ")}</option>)}
            </Select>
          </label>
        </div>
        <p className="hint">New accounts always start with unverified
          credentials — verification happens through the credential
          review workflow.</p>
        <Button disabled={busy}>{busy ? "Creating…" : "Create user"}</Button>
      </form>
    </Card>
  );
}
