import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md";

export default function Button({
  variant = "primary", size = "md", className = "", children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant; size?: Size; children: ReactNode;
}) {
  return (
    <button className={`btn btn-${variant} btn-${size} ${className}`}
            {...rest}>
      {children}
    </button>
  );
}
