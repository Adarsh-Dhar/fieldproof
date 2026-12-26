import { useState } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "../Sidebar";
import Topbar from "./Topbar";
import { ToastProvider } from "../ui/Toast";

/** Shared application chrome: sidebar, topbar and routed content. */
export default function AppShell() {
  const [navOpen, setNavOpen] = useState(false);
  return (
    <ToastProvider>
      <div className="shell">
        <a className="skip-link" href="#main-content">Skip to main content</a>
        <Sidebar open={navOpen} onClose={() => setNavOpen(false)} />
        <div className="shell-body">
          <Topbar onMenu={() => setNavOpen(true)} />
          <main className="page" id="main-content" tabIndex={-1}>
            <Outlet />
          </main>
        </div>
      </div>
    </ToastProvider>
  );
}
