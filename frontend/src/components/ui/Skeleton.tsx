export default function Skeleton({ lines = 3, height = 14 }: {
  lines?: number; height?: number;
}) {
  return (
    <div className="skeleton-block" aria-hidden
         style={{ minHeight: height }}>
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton-line"
             style={{ width: i === lines - 1 ? "60%" : "100%" }} />
      ))}
    </div>
  );
}
