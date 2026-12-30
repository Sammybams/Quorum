/** Grey shapes that stand in for content while it loads. */
export function SkeletonLines({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  const widths = ["medium", "long", "short"];
  return (
    <div className="skeleton-lines" role="status">
      <span className="sr-only">{label}</span>
      {Array.from({ length: lines }).map((_, index) => (
        <div key={index} className={`skeleton-line ${widths[index % widths.length]}`} />
      ))}
    </div>
  );
}

export function SkeletonHead() {
  return (
    <header className="page-head skeleton-head" aria-hidden="true">
      <div className="skeleton-line title" />
      <div className="skeleton-line medium" />
    </header>
  );
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="panel-card meeting-list skeleton-panel" aria-hidden="true">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="meeting-row">
          <div className="skeleton-tile" />
          <div className="skeleton-lines">
            <div className="skeleton-line medium" />
            <div className="skeleton-line short" />
          </div>
        </div>
      ))}
    </div>
  );
}
