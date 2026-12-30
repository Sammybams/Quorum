"use client";

import { useEffect, useState } from "react";

/** The server sleeps when nobody has used it for a while. Nudge it as soon as a page opens, not when a button is pressed. */
export default function WakeServer() {
  useEffect(() => {
    fetch("/api/backend/health", { cache: "no-store" }).catch(() => {});
  }, []);
  return null;
}

/** Explains a long wait, once it is long enough to look broken. */
export function SlowNote({ waiting }: { waiting: boolean }) {
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [waiting]);

  return (
    <div role="status">
      {slow ? <p className="status-note is-info">Quorum is waking up. This can take up to a minute. Keep this page open.</p> : null}
    </div>
  );
}
