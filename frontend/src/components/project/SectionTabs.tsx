import { Link, useLocation, useParams } from "react-router-dom";

const SUBTABS: Record<string, [string, string][]> = {
  evidence: [
    ["files", "Files"], ["quality", "Quality"],
    ["map", "Map"], ["sources", "Sources"],
  ],
  audit: [
    ["summary", "Summary"], ["findings", "Findings"],
    ["claims", "Claims & Challenges"], ["history", "History"],
  ],
  review: [
    ["queue", "Review Queue"], ["remediation", "Remediation"],
    ["reaudit", "Re-audit"], ["comparison", "Comparison"],
    ["approval", "Approval"],
  ],
};

/** Second-level tab bar inside Evidence / Audit / Review & Actions. */
export default function SectionTabs() {
  const { projectId = "" } = useParams();
  const { pathname } = useLocation();
  const m = pathname.match(/^\/projects\/[^/]+\/([^/]+)/);
  const section = m?.[1] ?? "";
  const items = SUBTABS[section];
  if (!items) return null;
  const base = `/projects/${encodeURIComponent(projectId)}/${section}`;

  return (
    <nav className="section-tabs" aria-label={`${section} sections`}>
      {items.map(([sub, label]) => {
        const target = `${base}/${sub}`;
        const active = pathname === target || pathname.startsWith(`${target}/`)
          || (sub === items[0][0] && pathname === `${base}`);
        return (
          <Link key={sub} to={target}
                className={`section-tab${active ? " active" : ""}`}
                aria-current={active ? "page" : undefined}>
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
