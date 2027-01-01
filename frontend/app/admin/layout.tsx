"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import BrandWordmark from "@/components/brand-wordmark";
import { apiGet } from "@/lib/api";
import { readSession } from "@/lib/session";

type Me = { role: "creator" | "reviewer" | null; two_step_on: boolean };

/** The Quorum team's own area. What it hides is a courtesy: the server checks every request. */
export default function TeamLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [home, setHome] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setHome(readSession()?.workspace_slug || null);
    apiGet<Me>("/team/me")
      .then(setMe)
      .catch((err) => setError(err instanceof Error ? err.message : "This page didn't load. Refresh it."));
  }, []);

  const tab = (href: string, label: string) => (
    <Link href={href} aria-current={pathname === href ? "page" : undefined}>
      {label}
    </Link>
  );

  return (
    <main className="review-page">
      <Link className="wordmark" href={home ? `/${home}/dashboard` : "/"}>
        <BrandWordmark />
      </Link>
      {error ? (
        <p className="form-error" role="alert">
          {error} {home ? null : <Link href="/login">Sign in</Link>}
        </p>
      ) : !me ? (
        <p>Loading…</p>
      ) : !me.role ? (
        <p className="status-note is-info">Only the Quorum team can open this.</p>
      ) : !me.two_step_on ? (
        <p className="status-note is-warning">
          Turn on {home ? <Link href={`/${home}/settings/two-step`}>two-step sign-in</Link> : "two-step sign-in"} first. It protects the
          documents kept here.
        </p>
      ) : (
        <>
          <nav className="review-nav" aria-label="Quorum team">
            {tab("/admin/verification", "Associations")}
            {me.role === "creator" ? tab("/admin/team", "Team") : null}
          </nav>
          {children}
        </>
      )}
    </main>
  );
}
