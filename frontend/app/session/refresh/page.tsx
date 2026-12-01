"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { refreshSession } from "@/lib/api";

function safeNextPath(): string {
  const next = new URLSearchParams(window.location.search).get("next") || "";
  // Only same-site paths; reject protocol-relative ("//evil.com") and backslash tricks.
  return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/login";
}

export default function SessionRefreshPage() {
  const router = useRouter();

  useEffect(() => {
    const next = safeNextPath();
    refreshSession().then((ok) => {
      if (ok && next !== "/session/refresh") {
        router.replace(next);
        router.refresh();
      } else {
        router.replace("/login");
      }
    });
  }, [router]);

  return (
    <main className="empty-state full">
      <p>Checking your session…</p>
    </main>
  );
}
