export default function LoadingState({ label = "Loading…" }: {
  label?: string;
}) {
  return (
    <p className="hint" role="status">
      <span className="spinner" />{label}
    </p>
  );
}
