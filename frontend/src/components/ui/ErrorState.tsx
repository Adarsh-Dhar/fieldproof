import type { ReactNode } from "react";

export default function ErrorState({ message, onRetry, children }: {
  message: string; onRetry?: () => void; children?: ReactNode;
}) {
  return (
    <div className="ui-error" role="alert">
      <p className="error">{message}</p>
      {onRetry && <button type="button" className="link" onClick={onRetry}>
        Try again</button>}
      {children}
    </div>
  );
}
