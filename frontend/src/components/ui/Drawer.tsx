import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";
import IconButton from "./IconButton";

/** Right-side detail drawer. Closes on Escape and backdrop click. */
export default function Drawer({ open, onClose, title, children, width }: {
  open: boolean; onClose: () => void; title?: ReactNode;
  children: ReactNode; width?: number;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true"
             style={width ? { width } : undefined}>
        <header className="drawer-head">
          <h2>{title}</h2>
          <IconButton label="Close" onClick={onClose}><X size={18} /></IconButton>
        </header>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}
