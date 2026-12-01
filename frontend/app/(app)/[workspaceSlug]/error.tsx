"use client";

import Link from "next/link";

// Server error messages are hidden in production builds, so this stays generic.
export default function WorkspaceError({ reset }: { error: Error; reset: () => void }) {
  return (
    <section className="empty-state full">
      <span className="material-symbols-outlined" aria-hidden="true">
        error
      </span>
      <h1>We couldn&apos;t load this page</h1>
      <p>You may not have access to it in this workspace, or the server is unavailable right now.</p>
      <div style={{ display: "flex", gap: 12, justifyContent: "center" }}>
        <button type="button" className="btn-secondary" onClick={reset}>
          Try again
        </button>
        <Link href="/login" className="btn-primary">
          Switch account
        </Link>
      </div>
    </section>
  );
}
