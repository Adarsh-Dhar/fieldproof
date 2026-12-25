import { NavLink } from "react-router-dom";

const LINKS = [
  ["/", "Overview"],
  ["/projects", "Projects"],
  ["/demo", "Guided demo"],
  ["/new", "New project"],
  ["/upload", "Evidence upload"],
  ["/readiness", "Evidence readiness"],
  ["/map", "Evidence Map"],
  ["/audit", "Run audit"],
  ["/findings", "Findings"],
  ["/workbench", "Review workbench"],
  ["/trace", "Traceability"],
  ["/approval", "Approval"],
  ["/claims", "Claim review"],
  ["/reaudit", "Re-audit"],
  ["/compare", "Run comparison"],
  ["/report", "Report"],
] as const;

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <strong>FieldProof</strong>
        <span>NBW evidence audit</span>
      </div>
      <nav>
        {LINKS.map(([to, label]) => (
          <NavLink key={to} to={to} end={to === "/"}
                   className={({ isActive }) => (isActive ? "active" : "")}>
            {label}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
