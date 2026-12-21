import { HashRouter, Route, Routes } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import Projects from "./pages/Projects";
import NewProject from "./pages/NewProject";
import EvidenceUpload from "./pages/EvidenceUpload";
import AuditExecution from "./pages/AuditExecution";
import Findings from "./pages/Findings";
import ClaimReview from "./pages/ClaimReview";
import Approval from "./pages/Approval";
import ReAudit from "./pages/ReAudit";
import Report from "./pages/Report";

export default function App() {
  return (
    <HashRouter>
      <div className="layout">
        <Sidebar />
        <main>
          <Routes>
            <Route path="/" element={<Projects />} />
            <Route path="/new" element={<NewProject />} />
            <Route path="/upload" element={<EvidenceUpload />} />
            <Route path="/audit" element={<AuditExecution />} />
            <Route path="/findings" element={<Findings />} />
            <Route path="/claims" element={<ClaimReview />} />
            <Route path="/approval" element={<Approval />} />
            <Route path="/reaudit" element={<ReAudit />} />
            <Route path="/report" element={<Report />} />
          </Routes>
        </main>
      </div>
    </HashRouter>
  );
}
