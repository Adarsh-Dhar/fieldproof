import { useState } from "react";
import { Menu } from "lucide-react";
import Breadcrumbs from "./Breadcrumbs";
import UserMenu from "./UserMenu";

export default function Topbar({ onMenu }: { onMenu: () => void }) {
  return (
    <header className="topbar">
      <button className="topbar-menu" onClick={onMenu}
              aria-label="Open navigation">
        <Menu size={20} />
      </button>
      <Breadcrumbs />
      <div className="topbar-right">
        <UserMenu />
      </div>
    </header>
  );
}
