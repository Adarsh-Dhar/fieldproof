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
        <Sidebar open={navOpen} onClose={() => setNavOpen(false)} />
        <div className="shell-body">
          <Topbar onMenu={() => setNavOpen(true)} />
          <main className="page">
            <Outlet />
          </main>
        </div>
      </div>
    </ToastProvider>
  );
}
