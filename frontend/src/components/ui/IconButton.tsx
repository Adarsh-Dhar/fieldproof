import type { ButtonHTMLAttributes, ReactNode } from "react";

/** Icon-only button with an accessible label (rendered as title + aria). */
export default function IconButton({ label, className = "",
                                      children, ...rest }: {
  label: string; children: ReactNode;
} & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={`icon-btn ${className}`}
            aria-label={label} title={label} {...rest}>
      {children}
    </button>
  );
}
