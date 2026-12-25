import type { ReactNode } from "react";
import { Inbox } from "lucide-react";

export default function EmptyState({ title = "Nothing here yet",
                                     message, action, children }: {
  title?: string; message?: ReactNode; action?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="ui-empty">
      <Inbox size={28} aria-hidden className="ui-empty-icon" />
      <h3>{title}</h3>
      {message && <p className="hint">{message}</p>}
      {action}
      {children}
    </div>
  );
}
