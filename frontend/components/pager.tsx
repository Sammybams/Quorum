import Link from "next/link";

/** "Showing 51–100 of 230" with previous/next links that keep the other query parameters. */
export default function Pager({
  page,
  pageSize,
  total,
  basePath,
  params = {},
  noun = "items",
}: {
  page: number;
  pageSize: number;
  total: number;
  basePath: string;
  params?: Record<string, string | undefined>;
  noun?: string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize && page <= 1) {
    return null;
  }
  const first = Math.min(total, (page - 1) * pageSize + 1);
  const last = Math.min(total, page * pageSize);

  function href(target: number) {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value) query.set(key, value);
    }
    if (target > 1) query.set("page", String(target));
    const text = query.toString();
    return text ? `${basePath}?${text}` : basePath;
  }

  return (
    <nav className="pager" aria-label="Pagination">
      <span>
        {total === 0 ? `No ${noun}` : `Showing ${first}–${last} of ${total} ${noun}`}
      </span>
      <div className="pager-links">
        {page > 1 ? (
          <Link className="btn-ghost" href={href(page - 1)} rel="prev">
            <span className="material-symbols-outlined" aria-hidden="true">chevron_left</span>
            Previous
          </Link>
        ) : null}
        <span className="pager-count">
          Page {Math.min(page, pages)} of {pages}
        </span>
        {page < pages ? (
          <Link className="btn-ghost" href={href(page + 1)} rel="next">
            Next
            <span className="material-symbols-outlined" aria-hidden="true">chevron_right</span>
          </Link>
        ) : null}
      </div>
    </nav>
  );
}
