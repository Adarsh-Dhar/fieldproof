export default function MetricCard({ label, value, hint }: {
  label: string; value: number; hint?: string;
}) {
  return (
    <div className="card metric-card">
      <div className="metric-value">{value}</div>
      <div className="metric-label">{label}</div>
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}
