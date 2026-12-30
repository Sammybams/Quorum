"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { apiGet, apiPost } from "@/lib/api";

type News = { id: number; title: string; body: string; link?: string | null; read_at?: string | null; created_at: string };
type Page = { items: News[]; unread: number };

function when(value: string) {
  const date = new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
  const minutes = Math.round((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  return date.toLocaleDateString("en-GB", { timeZone: "Africa/Lagos", day: "numeric", month: "short" });
}

/** Tasks you've been given and announcements, behind the bell. */
export default function NewsBell({ workspaceSlug }: { workspaceSlug: string }) {
  const pathname = usePathname();
  const [workspaceId, setWorkspaceId] = useState<number | null>(null);
  const [news, setNews] = useState<Page | null>(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const wrap = useRef<HTMLDivElement | null>(null);
  const button = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    let current = true;
    apiGet<{ id: number }>(`/workspaces/slug/${workspaceSlug}`)
      .then((workspace) => current && setWorkspaceId(workspace.id))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [workspaceSlug]);

  const load = useCallback(async () => {
    if (workspaceId === null) return;
    try {
      setNews(await apiGet<Page>(`/workspaces/${workspaceId}/notifications`));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [workspaceId]);

  // Look again when moving between pages, rather than all the time.
  useEffect(() => {
    load();
    setOpen(false);
  }, [load, pathname]);

  useEffect(() => {
    if (!open) return;
    function away(event: PointerEvent) {
      if (!wrap.current?.contains(event.target as Node)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    }
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  async function toggle() {
    if (open) return setOpen(false);
    setOpen(true);
    if (!news?.unread || workspaceId === null) return;
    try {
      await apiPost(`/workspaces/${workspaceId}/notifications/read`, {});
      setNews((current) => (current ? { ...current, unread: 0 } : current)); // what was new stays marked until next time
    } catch {
      // They'll still be marked as new next time.
    }
  }

  const unread = news?.unread || 0;
  return (
    <div className="profile-menu-wrap" ref={wrap}>
      <button
        ref={button}
        type="button"
        className="icon-button news-button"
        aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}
        aria-expanded={open}
        onClick={toggle}
      >
        <span className="material-symbols-outlined" aria-hidden="true">
          notifications
        </span>
        {unread ? <span className="news-count">{unread > 9 ? "9+" : unread}</span> : null}
      </button>
      {open ? (
        <div className="news-menu" role="region" aria-label="Notifications">
          <h2>Notifications</h2>
          {failed ? (
            <p className="muted-copy">We couldn&apos;t load these. Try again in a moment.</p>
          ) : !news ? (
            <p className="muted-copy">Loading…</p>
          ) : !news.items.length ? (
            <p className="muted-copy">Nothing yet. Tasks you&apos;re given and announcements show up here.</p>
          ) : (
            <ul>
              {news.items.map((item) => (
                <li key={item.id}>
                  <Link href={item.link || `/${workspaceSlug}/announcements`} className={item.read_at ? "" : "is-new"} onClick={() => setOpen(false)}>
                    <strong>{item.title}</strong>
                    <span className="news-body">{item.body}</span>
                    <small>{when(item.created_at)}</small>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
