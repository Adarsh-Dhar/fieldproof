import type { HTMLAttributes, ReactNode } from "react";

export default function Card({ title, actions, children, className = "",
                                padded = true, ...rest }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode;
  className?: string; padded?: boolean;
} & Omit<HTMLAttributes<HTMLElement>, "title">) {
  return (
    <section className={`ui-card ${className}`} {...rest}>
      {(title || actions) && (
        <header className="ui-card-head">
          <h2 className="ui-card-title">{title}</h2>
          {actions && <div className="ui-card-actions">{actions}</div>}
        </header>
      )}
      <div className={padded ? "ui-card-body" : ""}>{children}</div>
    </section>
  );
}
