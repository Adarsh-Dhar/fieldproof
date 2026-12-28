import { useEffect, useState } from "react";
import {
  HashRouter, Navigate, Route, Routes, useSearchParams,
} from "react-router-dom";
import { api, setToken, setCurrentUser, signOut,
         getCurrentUser, SessionUser } from "./api/client";
import { auth0Config, auth0Login, auth0Logout, getAuth0User,
         handleAuth0Redirect } from "./auth0";
import { AuthContext } from "./context/AuthContext";
import { ProjectSelectionProvider } from "./context/ProjectSelectionContext";
import { useSelection } from "./api/selection";
import AppShell from "./components/layout/AppShell";
import Overview from "./pages/Overview";
import Projects from "./pages/Projects";
import MyWork from "./pages/MyWork";
import GlobalReports from "./pages/GlobalReports";
import Settings from "./pages/Settings";
import DemoMode from "./pages/DemoMode";
import PresentationMode from "./pages/PresentationMode";
import Architecture from "./pages/Architecture";
import NewProject from "./pages/NewProject";
import ProjectLayout from "./layouts/ProjectLayout";
import ProjectOverview from "./pages/ProjectOverview";
import EvidenceUpload from "./pages/EvidenceUpload";
import EvidenceReadiness from "./pages/EvidenceReadiness";
import EvidenceMap from "./pages/EvidenceMap";
import Traceability from "./pages/Traceability";
import AuditExecution from "./pages/AuditExecution";
import AuditHistory from "./pages/AuditHistory";
import Findings from "./pages/Findings";
import ClaimReview from "./pages/ClaimReview";
import ReviewWorkbench from "./pages/ReviewWorkbench";
import RemediationBoard from "./pages/RemediationBoard";
import ReAudit from "./pages/ReAudit";
import Compare from "./pages/Compare";
import Approval from "./pages/Approval";
import Report from "./pages/Report";
import Biodiversity from "./pages/Biodiversity";

/** Gate the UI behind the backend session token when auth is enabled.
 *  With no FIELDPROOF_API_KEY on the server every call succeeds and this
 *  renders the app directly. */
function AuthGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<"checking" | "login" | "ok">("checking");
  const [mode, setMode] = useState<"user" | "key" | "register">("user");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [key, setKey] = useState("");
  const [err, setErr] = useState("");
  const [who, setWho] = useState(getCurrentUser());
  const [sso, setSso] = useState(false);
  const [registrationEnabled, setRegistrationEnabled] = useState(false);
  // null = not yet fetched; the UI stays permissive until /auth/me
  // resolves (the backend remains the enforcement point regardless).
  const [perms, setPerms] = useState<string[] | null>(null);

  useEffect(() => {
    (async () => {
      // Complete an Auth0 redirect callback first, if present.
      await handleAuth0Redirect();
      const [ssoCfg, authCfg] = await Promise.all([
        auth0Config(), api.authConfig().catch(() => null),
      ]);
      const ssoOn = !!ssoCfg;
      setSso(ssoOn);
      setRegistrationEnabled(!!authCfg?.registration_enabled);
      if (!authCfg?.registration_enabled) setMode("user");
      // Signed in via SSO? /auth/me provisions the FieldProof user record
      // and returns role/credential status — use it as the identity.
      if (ssoOn && (await getAuth0User())) {
        try {
          const me = await api.me();
          setCurrentUser(me as SessionUser);
          setWho(me as SessionUser);
          setState("ok");
          return;
        } catch { /* fall through to the normal gate */ }
      }
      api.listProjects()
        .then(() => setState("ok"))
        .catch((e) => setState(
          String(e?.message ?? e).includes("401") || e?.status === 401
            ? "login" : "ok"));
    })();
  }, []);

  // Load the session's permission set once authenticated so pages can
  // hide actions the role cannot perform (backend still enforces).
  useEffect(() => {
    if (state !== "ok") { setPerms(null); return; }
    api.me()
      .then((m) => setPerms(m.permissions ?? []))
      .catch(() => setPerms([]));
  }, [state]);

  async function submitUser(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const r = await api.loginUser(email, password);
      setToken(r.token);
      setCurrentUser(r.user);
      setWho(r.user);
      setState("ok");
    } catch (ex: any) { setErr(String(ex?.message ?? ex)); }
  }

  async function submitRegister(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const r = await api.register(fullName, email, password);
      setToken(r.token);
      setCurrentUser(r.user);
      setWho(r.user);
      setState("ok");
    } catch (ex: any) { setErr(String(ex?.message ?? ex)); }
  }

  async function submitKey(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const r = await api.login(key);
      setToken(r.token);
      setCurrentUser(null);
      setState("ok");
    } catch (ex: any) { setErr(String(ex?.message ?? ex)); }
  }

  async function logout() {
    try { await api.logout(); } catch { /* session may already be gone */ }
    if (await getAuth0User()) {
      try { await auth0Logout(); } catch { /* already signed out */ }
    }
    signOut();
    setWho(null);
    setPerms(null);
    setState("login");
  }

  if (state === "checking") return <p className="hint">Connecting…</p>;
  if (state === "login") {
    return (
      <section className="auth-wrap">
        <form className="card auth-card"
              onSubmit={mode === "user" ? submitUser
                       : mode === "register" ? submitRegister : submitKey}>
          <div className="brand">
            <strong>FieldProof</strong>
            <span>Ecological audit platform</span>
          </div>
          {sso && (
            <p>
              <button type="button" className="btn btn-secondary"
                      onClick={() => auth0Login()}>
                Continue with SSO
              </button>
            </p>
          )}
          {mode === "register" ? (
            <>
              <p>Create a FieldProof account. New accounts start as
                read-only auditors — an administrator assigns elevated
                roles and verifies professional credentials.</p>
              <label>Full name
                <input type="text" required autoFocus value={fullName}
                  onChange={(e) => setFullName(e.target.value)} />
              </label>
              <label>Email
                <input type="email" required value={email}
                  onChange={(e) => setEmail(e.target.value)} />
              </label>
              <label>Password <span className="hint">(min 12 characters)</span>
                <input type="password" required minLength={12} value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </label>
            </>
          ) : mode === "user" ? (
            <>
              <p>Sign in with your FieldProof account. Review decisions are
                recorded against your authenticated identity.</p>
              <label>Email
                <input type="email" required autoFocus value={email}
                  onChange={(e) => setEmail(e.target.value)} />
              </label>
              <label>Password
                <input type="password" required value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </label>
            </>
          ) : (
            <>
              <p>Service access: enter the deployment API key once — the app
                exchanges it for a short-lived session token. Review actions
                are attributed to the service identity, not an individual.
              </p>
              <label>API key
                <input type="password" required autoFocus value={key}
                  onChange={(e) => setKey(e.target.value)} />
              </label>
            </>
          )}
          {err && <p className="error">{err}</p>}
          <button className="btn btn-primary btn-md btn-block">
            {mode === "user" ? "Sign in"
              : mode === "register" ? "Create account" : "Sign in with API key"}
          </button>
          <p className="hint">
            {mode !== "key" && (mode === "register" || registrationEnabled) && (
              <a href="#" onClick={(e) => { e.preventDefault();
                setMode(mode === "register" ? "user" : "register"); setErr(""); }}>
                {mode === "register"
                  ? "Back to sign in"
                  : "Create a new account"}
              </a>
            )}
            {" · "}
            <a href="#" onClick={(e) => { e.preventDefault();
              setMode(mode === "key" ? "user" : "key"); setErr(""); }}>
              {mode === "key"
                ? "Sign in with an account instead"
                : "Use an API key instead"}
            </a>
          </p>
        </form>
      </section>
    );
  }
  const can = (permission: string) =>
    perms === null || perms.includes(permission);
  return (
    <AuthContext.Provider value={{
      user: who, permissions: perms ?? [], can, logout,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

/** Old flat routes → project workspace sections. The currently selected
 *  project is used; when none exists the user is sent to the project
 *  directory with a notice. All query params (?run, ?severity, ?verdict,
 *  ?tracking, ?finding …) are preserved. */
function LegacyRedirect({ section }: { section: string }) {
  const { project, projectsLoaded } = useSelection();
  const [params] = useSearchParams();
  const qs = params.toString();
  const suffix = qs ? `?${qs}` : "";
  if (!projectsLoaded) return <p className="hint">Loading…</p>;
  if (!project) {
    return <Navigate to={`/projects${qs ? `?${qs}&` : "?"}need_project=1`}
                     replace />;
  }
  return <Navigate
    to={`/projects/${encodeURIComponent(project)}/${section}${suffix}`}
    replace />;
}

export default function App() {
  return (
    <AuthGate>
      <HashRouter>
        <ProjectSelectionProvider>
          <Routes>
            <Route element={<AppShell />}>
              <Route path="/" element={<Overview />} />
              <Route path="/projects" element={<Projects />} />
              <Route path="/work" element={<MyWork />} />
              <Route path="/reports" element={<GlobalReports />} />
              <Route path="/biodiversity" element={<Biodiversity />} />
              <Route path="/settings" element={<Settings />} />
              <Route path="/new" element={<NewProject />} />
              <Route path="/demo" element={<DemoMode />} />
              <Route path="/presentation" element={<PresentationMode />} />
              <Route path="/architecture" element={<Architecture />} />

              <Route path="/projects/:projectId" element={<ProjectLayout />}>
                <Route index element={<ProjectOverview />} />
                <Route path="evidence" element={<Navigate to="files" replace />} />
                <Route path="evidence/files" element={<EvidenceUpload />} />
                <Route path="evidence/quality" element={<EvidenceReadiness />} />
                <Route path="evidence/map" element={<EvidenceMap />} />
                <Route path="evidence/sources" element={<Traceability />} />
                <Route path="audit" element={<Navigate to="summary" replace />} />
                <Route path="audit/summary" element={<AuditExecution />} />
                <Route path="audit/findings" element={<Findings />} />
                <Route path="audit/claims" element={<ClaimReview />} />
                <Route path="audit/history" element={<AuditHistory />} />
                <Route path="review" element={<Navigate to="queue" replace />} />
                <Route path="review/queue" element={<ReviewWorkbench />} />
                <Route path="review/remediation" element={<RemediationBoard />} />
                <Route path="review/reaudit" element={<ReAudit />} />
                <Route path="review/comparison" element={<Compare />} />
                <Route path="review/approval" element={<Approval />} />
                <Route path="reports" element={<Report />} />
              </Route>

              {/* Legacy flat routes — redirect into the project workspace. */}
              <Route path="/upload" element={<LegacyRedirect section="evidence/files" />} />
              <Route path="/readiness" element={<LegacyRedirect section="evidence/quality" />} />
              <Route path="/map" element={<LegacyRedirect section="evidence/map" />} />
              <Route path="/trace" element={<LegacyRedirect section="evidence/sources" />} />
              <Route path="/audit" element={<LegacyRedirect section="audit/summary" />} />
              <Route path="/findings" element={<LegacyRedirect section="audit/findings" />} />
              <Route path="/claims" element={<LegacyRedirect section="audit/claims" />} />
              <Route path="/workbench" element={<LegacyRedirect section="review/queue" />} />
              <Route path="/reaudit" element={<LegacyRedirect section="review/reaudit" />} />
              <Route path="/compare" element={<LegacyRedirect section="review/comparison" />} />
              <Route path="/approval" element={<LegacyRedirect section="review/approval" />} />
              <Route path="/report" element={<LegacyRedirect section="reports" />} />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </ProjectSelectionProvider>
      </HashRouter>
    </AuthGate>
  );
}
