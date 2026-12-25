import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/** Simple popover dropdown triggered by a button. */
export default function Dropdown({ trigger, children, align = "right" }: {
  trigger: ReactNode; children: ReactNode; align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="ui-dropdown" ref={ref}>
      <button type="button" className="ui-dropdown-trigger"
              aria-haspopup="menu" aria-expanded={open}
              onClick={() => setOpen((o) => !o)}>
        {trigger}<ChevronDown size={14} aria-hidden />
      </button>
      {open && (
        <div className={`ui-dropdown-pop ${align}`} role="menu">
          {children}
        </div>
      )}
    </div>
  );
}
