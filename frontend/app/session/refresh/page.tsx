"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { LoadProblem } from "@/components/page-problem";
import { refreshSession } from "@/lib/api";
import { UNAVAILABLE } from "@/lib/upstream";

function safeNextPath(): string {
  const next = new URLSearchParams(window.location.search).get("next") || "";
  // Only same-site paths; reject protocol-relative ("//evil.com") and backslash tricks.
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/login";
}

export default function SessionRefreshPage() {
  const router = useRouter();
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    const next = safeNextPath();
    refreshSession().then((ok) => {
      if (ok && next !== "/session/refresh") {
        router.replace(next);
        router.refresh();
      } else {
        router.replace("/login");
      }
    }).catch(() => setUnavailable(true)); // still signed in; the server just didn't answer
  }, [router]);

  if (unavailable) {
    return (
      <main className="page-problem-screen">
        <LoadProblem digest={UNAVAILABLE} />
      </main>
    );
  }

  return (
    <main className="empty-state full">
      <p>Checking your session…</p>
    </main>
  );
}
