const COLORS: Record<string, string> = {
  passed: "#2e7d32", failed: "#c62828", not_recorded: "#ef6c00",
  unknown: "#6a1b9a", not_applicable: "#546e7a", review_required: "#1565c0",
  not_run: "#b71c1c", incomplete: "#e65100", partial: "#ef6c00",
  ran: "#2e7d32", pending: "#546e7a", supported: "#2e7d32",
  partly_supported: "#f9a825", not_supported: "#e65100",
  contradicted: "#c62828", cannot_assess: "#6a1b9a",
  critical: "#b71c1c", high: "#e65100", medium: "#f9a825", low: "#546e7a",
  disputed: "#b71c1c", accepted: "#2e7d32", challenged: "#e65100",
  invalid: "#b71c1c", proposed: "#1565c0", completed: "#2e7d32",
  new: "#1565c0", added: "#2e7d32", removed: "#b71c1c",
  modified: "#b26a00", unchanged: "#546e7a",
};

export default function StatusBadge({ value }: { value?: string }) {
  if (!value) return <span className="badge">—</span>;
  const color = COLORS[value] ?? "#546e7a";
  return <span className="badge" style={{ borderColor: color, color }}>
    {value.replace(/_/g, " ")}
  </span>;
}
