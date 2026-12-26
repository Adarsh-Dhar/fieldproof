import { Link, useLocation } from "react-router-dom";
import { useProjectMeta } from "../project/useProjectMeta";

const SECTION_LABELS: Record<string, string> = {
  evidence: "Evidence",
  audit: "Audit",
  review: "Review & Actions",
  reports: "Reports",
};

const SUB_LABELS: Record<string, string> = {
  files: "Files", quality: "Quality", map: "Map", sources: "Sources",
  summary: "Summary", findings: "Findings", claims: "Claims & Challenges",
  history: "History",
  queue: "Review Queue", remediation: "Remediation", reaudit: "Re-audit",
  comparison: "Comparison", approval: "Approval",
};

const TOP_LABELS: Record<string, string> = {
  "/": "Overview",
  "/projects": "Projects",
  "/work": "My Work",
  "/reports": "Reports",
  "/settings": "Settings",
  "/new": "New project",
  "/demo": "Guided demo",
  "/presentation": "Judge walkthrough",
};

export default function Breadcrumbs() {
  const { pathname } = useLocation();
  const projectMatch = pathname.match(/^\/projects\/([^/]+)(?:\/(.*))?$/);
  const { meta } = useProjectMeta(projectMatch?.[1] ?? "");

  const crumbs: { label: string; to?: string }[] = [];
  if (projectMatch) {
    const [, projectId, rest = ""] = projectMatch;
    crumbs.push({ label: "Projects", to: "/projects" });
    crumbs.push({ label: meta?.name || projectId });
    const [section, sub] = rest.split("/").filter(Boolean);
    if (section && SECTION_LABELS[section]) {
      crumbs.push({ label: SECTION_LABELS[section] });
      if (sub && SUB_LABELS[sub]) crumbs.push({ label: SUB_LABELS[sub] });
    } else if (!rest) {
      crumbs.push({ label: "Overview" });
    }
  } else {
    const top = TOP_LABELS[pathname] ?? pathname;
    crumbs.push({ label: top });
  }

  return (
    <nav className="breadcrumbs" aria-label="Breadcrumb">
      {crumbs.map((c, i) => (
        <span key={i} className="breadcrumb-item">
          {i > 0 && <span className="breadcrumb-sep" aria-hidden>/</span>}
          {c.to && i < crumbs.length - 1
            ? <Link to={c.to}>{c.label}</Link>
            : <span aria-current="page">{c.label}</span>}
        </span>
      ))}
    </nav>
  );
}
