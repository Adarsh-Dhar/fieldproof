import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, LogOut, UserRound } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { getToken } from "../../api/client";

export default function UserMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const serviceSession = !user && !!getToken();
  if (!user && !serviceSession) return null;

  const name = user?.full_name || "Service session";
  const role = user?.role?.replace(/_/g, " ") ?? "API key";
  const initials = user?.full_name
    ? user.full_name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()
    : "FP";

  return (
    <div className="usermenu">
      <button className="usermenu-btn" onClick={() => setOpen((o) => !o)}
              aria-haspopup="menu" aria-expanded={open}>
        <span className="usermenu-avatar" aria-hidden>{initials}</span>
        <span className="usermenu-id">
          <strong>{name}</strong>
          <span>{role}</span>
        </span>
        <ChevronDown size={15} aria-hidden />
      </button>
      {open && (
        <>
          <div className="usermenu-backdrop" onClick={() => setOpen(false)} />
          <div className="usermenu-pop" role="menu">
            <div className="usermenu-pop-head">
              <strong>{name}</strong>
              <span className="hint">{user?.email ?? "Deployment API key"}</span>
              {user?.credentials_status && (
                <span className="hint">
                  Credentials: {user.credentials_status.replace(/_/g, " ")}
                </span>
              )}
            </div>
            {user?.is_user && (
              <Link to="/settings" role="menuitem"
                    onClick={() => setOpen(false)}>
                <UserRound size={15} aria-hidden /> Profile &amp; settings
              </Link>
            )}
            <button role="menuitem" onClick={() => { setOpen(false); logout(); }}>
              <LogOut size={15} aria-hidden /> Sign out
            </button>
          </div>
        </>
      )}
    </div>
  );
}
