import { useState } from "react";
import {
  ClipboardList, FolderKanban, LayoutDashboard, FileText,
  CircleHelp, PanelLeftClose, PanelLeftOpen, Settings as SettingsIcon,
  Presentation, Network, Leaf,
} from "lucide-react";
import { Link, NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const LINKS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/work", label: "My Work", icon: ClipboardList },
  { to: "/reports", label: "Reports", icon: FileText },
  { to: "/biodiversity", label: "Biodiversity", icon: Leaf,
    permission: "biodiversity.read" },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
] as const;

const COLLAPSED_KEY = "fp_sidebar_collapsed";

export default function Sidebar({ open, onClose }: {
  open: boolean; onClose: () => void;
}) {
  const { can } = useAuth();
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem(COLLAPSED_KEY) === "1");

  function toggleCollapsed() {
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      return !c;
    });
  }

  const cls = `sidebar${collapsed ? " collapsed" : ""}${open ? " open" : ""}`;

  return (
    <>
      {open && <div className="sidebar-overlay" onClick={onClose} />}
      <aside className={cls} aria-label="Main navigation">
        <div className="sidebar-brand">
          <div className="brand-mark">FP</div>
          <div className="brand-text">
            <strong>FieldProof</strong>
            <span>Ecological audit platform</span>
          </div>
          <button className="sidebar-collapse" onClick={toggleCollapsed}
                  aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                  title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>
        {can("projects.manage") && (
          <Link to="/new" className="sidebar-new" onClick={onClose}
                title={collapsed ? "New project" : undefined}>
            <span className="sidebar-new-plus">+</span>
            <span className="sidebar-new-label">New project</span>
          </Link>
        )}
        <nav>
          {LINKS.filter((l) => !("permission" in l) || can(l.permission))
            .map(({ to, label, icon: Icon, ...rest }) => (
            <NavLink key={to} to={to} end={"end" in rest ? rest.end : false}
                     onClick={onClose}
                     className={({ isActive }) =>
                       `sidebar-link${isActive ? " active" : ""}`}
                     title={collapsed ? label : undefined}>
              <Icon size={17} aria-hidden />
              <span className="sidebar-link-label">{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <NavLink to="/demo" onClick={onClose}
                   className={({ isActive }) =>
                     `sidebar-link${isActive ? " active" : ""}`}
                   title={collapsed ? "Guided demo" : undefined}>
            <CircleHelp size={17} aria-hidden />
            <span className="sidebar-link-label">Guided demo</span>
          </NavLink>
          <NavLink to="/architecture" onClick={onClose}
                   className={({ isActive }) =>
                     `sidebar-link${isActive ? " active" : ""}`}
                   title={collapsed ? "Agent architecture" : undefined}>
            <Network size={17} aria-hidden />
            <span className="sidebar-link-label">Agent architecture</span>
          </NavLink>
          <NavLink to="/presentation" onClick={onClose}
                   className={({ isActive }) =>
                     `sidebar-link${isActive ? " active" : ""}`}
                   title={collapsed ? "Presenter mode" : undefined}>
            <Presentation size={17} aria-hidden />
            <span className="sidebar-link-label">Presenter mode</span>
          </NavLink>
        </div>
      </aside>
    </>
  );
}
