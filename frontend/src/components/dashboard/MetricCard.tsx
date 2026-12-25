export default function MetricCard({
  label,
  value,
  hint,
  onClick,
}: {
  label: string;
  value: number;
  hint?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="card metric-card dashboard-click"
      onClick={onClick}
      aria-label={`Open ${label}: ${value}`}
    >
      <div className="metric-value">{value}</div>
      <div className="metric-label">{label}</div>
      {hint && <div className="hint">{hint}</div>}
    </button>
  );
}
