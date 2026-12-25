import { Link, useLocation, useParams } from "react-router-dom";
import {
  ClipboardCheck, FileText, FolderOpen, ListChecks, ScrollText,
} from "lucide-react";

const TABS = [
  { to: "", label: "Overview", icon: FolderOpen, end: true },
  { to: "evidence/files", label: "Evidence", icon: ScrollText },
  { to: "audit/summary", label: "Audit", icon: ClipboardCheck },
  { to: "review/queue", label: "Review & Actions", icon: ListChecks },
  { to: "reports", label: "Reports", icon: FileText },
] as const;

/** The five workspace sections. Active state is derived from the URL so
 *  nested subsection routes keep their parent tab highlighted. */
export default function ProjectNavigation() {
  const { projectId = "" } = useParams();
  const { pathname } = useLocation();
  const base = `/projects/${encodeURIComponent(projectId)}`;

  return (
    <nav className="project-tabs" aria-label="Project sections">
      {TABS.map(({ to, label, icon: Icon, ...rest }) => {
        const target = to ? `${base}/${to}` : base;
        const active = to === ""
          ? pathname === base
          : pathname === target || pathname.startsWith(`${target}/`)
            || pathname.startsWith(`${base}/${to.split("/")[0]}/`);
        return (
          <Link key={label} to={target}
                className={`project-tab${active ? " active" : ""}`}
                aria-current={active ? "page" : undefined}>
            <Icon size={15} aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
