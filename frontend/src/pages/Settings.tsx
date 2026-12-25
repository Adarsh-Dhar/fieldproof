import { useCallback, useEffect, useState } from "react";
import {
  api, ApiError, type SessionUser,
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

const ROLES = ["read_only_auditor", "ecologist_reviewer",
               "project_manager", "administrator"];
const USER_STATUSES = ["active", "suspended", "disabled"];
const CRED_STATUSES = ["unverified", "submitted", "verified",
                       "rejected", "expired"];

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

  return (
    <Card title="Professional credentials">
      <p className="hint">Submit qualification details for verification.
        Review decisions additionally require verified credentials when the
        deployment enforces credential checks.</p>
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
      {creds && creds.length > 0 && (
        <table>
          <thead>
            <tr><th>Submitted</th><th>Status</th><th>Details</th>{isAdmin && <th></th>}</tr>
          </thead>
          <tbody>
            {creds.map((c) => (
              <CredentialRow key={c.id ?? c.credential_id} cred={c}
                             isAdmin={isAdmin} onDone={loadCreds} />
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function CredentialRow({ cred, isAdmin, onDone }: {
  cred: any; isAdmin: boolean; onDone: () => void;
}) {
  const [err, setErr] = useState("");
  const id = cred.id ?? cred.credential_id;
  const status = cred.status ?? "submitted";

  async function decide(decision: string) {
    setErr("");
    try {
      await api.decideCredential(id, decision);
      onDone();
    } catch (ex: any) {
      setErr(String(ex?.message ?? ex));
    }
  }

  return (
    <tr>
      <td>{cred.created_at ?? cred.submitted_at ?? "—"}</td>
      <td><Badge tone={status === "verified" ? "success"
        : status === "rejected" ? "danger" : "warning"}>
        {String(status).replace(/_/g, " ")}</Badge></td>
      <td><code>{JSON.stringify(cred.details ?? cred).slice(0, 120)}</code></td>
      {isAdmin && (
        <td>
          {status !== "verified" &&
            <Button size="sm" variant="secondary" onClick={() => decide("verified")}>Verify</Button>}{" "}
          {status !== "rejected" &&
            <Button size="sm" variant="ghost" onClick={() => decide("rejected")}>Reject</Button>}
          {err && <span className="error"> {err}</span>}
        </td>
      )}
    </tr>
  );
}

function UsersCard() {
  const [users, setUsers] = useState<any[] | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ full_name: "", email: "",
    password: "", role: "read_only_auditor",
    credentials_status: "unverified" });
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
        role: "read_only_auditor", credentials_status: "unverified" });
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
          <label>Credentials status
            <Select value={form.credentials_status}
              onChange={(e) => setForm({ ...form, credentials_status: e.target.value })}>
              {CRED_STATUSES.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </label>
        </div>
        <Button disabled={busy}>{busy ? "Creating…" : "Create user"}</Button>
      </form>
    </Card>
  );
}
