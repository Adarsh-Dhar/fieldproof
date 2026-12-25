import { useEffect, useState } from "react";
import { HashRouter, Route, Routes } from "react-router-dom";
import { api, setToken } from "./api/client";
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
  const [state, setState] = useState<"checking" | "ok" | "login">("checking");
  const [key, setKey] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    api.listProjects()
      .then(() => setState("ok"))
      .catch((e) => setState(String(e?.message ?? e).startsWith("401") ? "login" : "ok"));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const r = await api.login(key);
      setToken(r.token);
      setState("ok");
    } catch (ex: any) { setErr(String(ex?.message ?? ex)); }
  }

  if (state === "checking") return <p className="hint">Connecting…</p>;
  if (state === "login") {
    return (
      <section>
        <h1>FieldProof</h1>
        <form className="card" onSubmit={submit} style={{ maxWidth: 420 }}>
          <p>This deployment requires an API key. Enter it once — the app
            exchanges it for a short-lived session token.</p>
          <label>API key
            <input type="password" required autoFocus value={key}
              onChange={(e) => setKey(e.target.value)} />
          </label>
          {err && <p className="error">{err}</p>}
          <button>Sign in</button>
        </form>
      </section>
    );
  }
  return <>{children}</>;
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
