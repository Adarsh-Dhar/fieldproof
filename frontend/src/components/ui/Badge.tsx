import type { ReactNode } from "react";

type Tone = "neutral" | "success" | "warning" | "danger" | "info" | "accent";

const TONE_CLASS: Record<Tone, string> = {
  neutral: "badge-neutral",
  success: "badge-success",
  warning: "badge-warning",
  danger: "badge-danger",
  info: "badge-info",
  accent: "badge-accent",
};

export default function Badge({ tone = "neutral", children,
                                 className = "" }: {
  tone?: Tone; children: ReactNode; className?: string;
}) {
  return <span className={`ui-badge ${TONE_CLASS[tone]} ${className}`}>{children}</span>;
}
