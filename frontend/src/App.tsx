import { useEffect, useState } from "react";
import { HashRouter, Route, Routes } from "react-router-dom";
import { api, setToken, setCurrentUser, signOut,
         getCurrentUser } from "./api/client";
import Sidebar from "./components/Sidebar";
import Overview from "./pages/Overview";
import Projects from "./pages/Projects";
import DemoMode from "./pages/DemoMode";
import NewProject from "./pages/NewProject";
import EvidenceUpload from "./pages/EvidenceUpload";
import EvidenceReadiness from "./pages/EvidenceReadiness";
import EvidenceMap from "./pages/EvidenceMap";
import Traceability from "./pages/Traceability";
import Compare from "./pages/Compare";
import AuditExecution from "./pages/AuditExecution";
import Findings from "./pages/Findings";
import ReviewWorkbench from "./pages/ReviewWorkbench";
import ClaimReview from "./pages/ClaimReview";
import Approval from "./pages/Approval";
import ReAudit from "./pages/ReAudit";
import Report from "./pages/Report";

/** Gate the UI behind the backend session token when auth is enabled.
 *  With no FIELDPROOF_API_KEY on the server every call succeeds and this
 *  renders the app directly. */
function AuthGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<"checking" | "login" | "ok">("checking");
  const [mode, setMode] = useState<"user" | "key">("user");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [key, setKey] = useState("");
  const [err, setErr] = useState("");
  const [who, setWho] = useState(getCurrentUser());

  useEffect(() => {
    api.listProjects()
      .then(() => setState("ok"))
      .catch((e) => setState(
        String(e?.message ?? e).includes("401") || e?.status === 401
          ? "login" : "ok"));
  }, []);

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
    signOut();
    setWho(null);
    setState("login");
  }

  if (state === "checking") return <p className="hint">Connecting…</p>;
  if (state === "login") {
    return (
      <section>
        <h1>FieldProof</h1>
        <form className="card" onSubmit={mode === "user" ? submitUser : submitKey}
              style={{ maxWidth: 420 }}>
          {mode === "user" ? (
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
          <button>{mode === "user" ? "Sign in" : "Sign in with API key"}</button>
          <p className="hint">
            <a href="#" onClick={(e) => { e.preventDefault();
              setMode(mode === "user" ? "key" : "user"); setErr(""); }}>
              {mode === "user"
                ? "Use an API key instead"
                : "Sign in with an account instead"}
            </a>
          </p>
        </form>
      </section>
    );
  }
  return (
    <>
      {who?.is_user && (
        <div className="hint" style={{ position: "fixed", top: 8, right: 12,
                                      zIndex: 50 }}>
          Signed in as {who.full_name} ({who.role}){" "}
          <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>
            sign out</a>
        </div>
      )}
      {children}
    </>
  );
}

export default function App() {
  return (
    <AuthGate>
      <HashRouter>
        <div className="layout">
          <Sidebar />
          <main>
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/projects" element={<Projects />} />
              <Route path="/demo" element={<DemoMode />} />
              <Route path="/new" element={<NewProject />} />
              <Route path="/upload" element={<EvidenceUpload />} />
              <Route path="/readiness" element={<EvidenceReadiness />} />
              <Route path="/map" element={<EvidenceMap />} />
              <Route path="/trace" element={<Traceability />} />
              <Route path="/compare" element={<Compare />} />
              <Route path="/audit" element={<AuditExecution />} />
              <Route path="/findings" element={<Findings />} />
              <Route path="/workbench" element={<ReviewWorkbench />} />
              <Route path="/claims" element={<ClaimReview />} />
              <Route path="/approval" element={<Approval />} />
              <Route path="/reaudit" element={<ReAudit />} />
              <Route path="/report" element={<Report />} />
            </Routes>
          </main>
        </div>
      </HashRouter>
    </AuthGate>
  );
}
