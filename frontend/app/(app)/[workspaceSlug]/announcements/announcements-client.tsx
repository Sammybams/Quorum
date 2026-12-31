"use client";

import Link from "next/link";
import { FormEvent, ReactNode, useEffect, useState } from "react";

import { apiGet, apiPatch, apiPost } from "@/lib/api";

type Workspace = { id: number; slug: string; name: string };
type Role = { id: number; name: string };
type Announcement = {
  id: number;
  workspace_id: number;
  title: string;
  body: string;
  status: string;
  is_pinned: boolean;
  published_at: string | null;
  scheduled_for?: string | null;
  delivered_at?: string | null;
  delivery_count?: number;
  audience?: string;
  channels?: string[];
  target_role_ids?: number[];
  target_levels?: string[];
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

const AUDIENCES: Record<string, { label: string; icon: string; tone: string }> = {
  all_members: { label: "All members", icon: "groups", tone: "blue" },
  admins: { label: "Admins only", icon: "shield_person", tone: "violet" },
  general_members: { label: "General members", icon: "group", tone: "green" },
  paid_members: { label: "Members who have paid", icon: "paid", tone: "green" },
  dues_defaulters: { label: "Members who owe dues", icon: "payments", tone: "amber" },
  roles: { label: "Specific roles", icon: "badge", tone: "violet" },
  levels: { label: "Specific levels", icon: "school", tone: "violet" },
};

const ZONE = "Africa/Lagos";

/** The server sends UTC times without saying so. */
function toDate(value: string) {
  return new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
}

function dayAndTime(value: string) {
  const options = { timeZone: ZONE, weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true } as const;
  return toDate(value).toLocaleString("en-GB", options);
}

function whenPosted(value: string) {
  const date = toDate(value);
  const day = (moment: Date) => Date.parse(moment.toLocaleDateString("en-CA", { timeZone: ZONE }));
  const days = Math.round((day(new Date()) - day(date)) / 86_400_000);
  if (days === 0) return `Today, ${date.toLocaleTimeString("en-GB", { timeZone: ZONE, hour: "numeric", minute: "2-digit", hour12: true })}`;
  if (days === 1) return "Yesterday";
  if (days > 1 && days < 7) return `${days} days ago`;
  return date.toLocaleDateString("en-GB", { timeZone: ZONE, day: "numeric", month: "long", year: "numeric" });
}

export default function AnnouncementsClient({
  workspace,
  initialAnnouncements,
  initialTotal,
  initialArchivedCount,
  emails,
  pager,
}: {
  workspace: Workspace;
  /** This page of current (not archived) announcements. */
  initialAnnouncements: Announcement[];
  initialTotal: number;
  initialArchivedCount: number;
  /** The Gmail this person's emails come from, "quorum" for Quorum's own address, or "off". */
  emails: string | null;
  pager?: ReactNode;
}) {
  const [announcements, setAnnouncements] = useState(initialAnnouncements);
  const [total, setTotal] = useState(initialTotal);
  const [archivedCount, setArchivedCount] = useState(initialArchivedCount);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [isPinned, setIsPinned] = useState(false);
  const [status, setStatus] = useState("published");
  const [scheduledFor, setScheduledFor] = useState("");
  const [audience, setAudience] = useState("all_members");
  const [channels, setChannels] = useState<string[]>(["in_app"]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [selectedRoleIds, setSelectedRoleIds] = useState<number[]>([]);
  const [targetLevels, setTargetLevels] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function loadRoles() {
      try {
        setRoles(await apiGet<Role[]>(`/workspaces/${workspace.id}/roles`));
      } catch {
        // The announcement list can still function without role targeting metadata.
      }
    }
    loadRoles();
  }, [workspace.id]);

  // A reminder started on the Dues page arrives already written, for the person to check and publish.
  useEffect(() => {
    const draft = new URLSearchParams(window.location.search);
    if (draft.get("audience") !== "dues_defaulters") return;
    setAudience("dues_defaulters");
    setTitle(draft.get("title")?.slice(0, 160) ?? "");
    setBody(draft.get("body")?.slice(0, 2000) ?? "");
    setChannels(["in_app", "email"]);
    window.history.replaceState(null, "", window.location.pathname);
  }, []);

  async function publishAnnouncement(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);

    try {
      const announcement = await apiPost<
        Announcement,
        {
          title: string;
          body: string;
          status: string;
          is_pinned: boolean;
          scheduled_for?: string;
          audience: string;
          channels: string[];
          target_role_ids: number[];
          target_levels: string[];
        }
      >(`/workspaces/${workspace.id}/announcements`, {
        title: title.trim(),
        body: body.trim(),
        status,
        is_pinned: isPinned,
        scheduled_for: scheduledFor ? new Date(scheduledFor).toISOString() : undefined,
        audience,
        channels,
        target_role_ids: selectedRoleIds,
        target_levels: targetLevels
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      });
      setAnnouncements((current) => [announcement, ...current]);
      setTotal((current) => current + 1);
      setTitle("");
      setBody("");
      setIsPinned(false);
      setStatus("published");
      setScheduledFor("");
      setAudience("all_members");
      setChannels(["in_app"]);
      setSelectedRoleIds([]);
      setTargetLevels("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to publish announcement.");
    } finally {
      setLoading(false);
    }
  }

  async function updateAnnouncement(announcementId: number, payload: Partial<Announcement>) {
    setLoading(true);
    setError(null);

    try {
      const updated = await apiPatch<Announcement, Partial<Announcement>>(
        `/workspaces/${workspace.id}/announcements/${announcementId}`,
        payload,
      );
      const before = announcements.find((item) => item.id === updated.id);
      const archivedNow = updated.status === "archived";
      if (before && (before.status === "archived") !== archivedNow) {
        setTotal((current) => current + (archivedNow ? -1 : 1));
        setArchivedCount((current) => current + (archivedNow ? 1 : -1));
      }
      setAnnouncements((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update announcement.");
    } finally {
      setLoading(false);
    }
  }

  function toggleChannel(channel: string, checked: boolean) {
    setChannels((current) => {
      if (checked) {
        return current.includes(channel) ? current : [...current, channel];
      }
      const next = current.filter((item) => item !== channel);
      return next.length ? next : ["in_app"];
    });
  }

  function toggleRole(roleId: number, checked: boolean) {
    setSelectedRoleIds((current) => (checked ? [...current, roleId] : current.filter((item) => item !== roleId)));
  }

  const current = announcements.filter((item) => item.status !== "archived");
  const groups = [
    { title: "Pinned", items: current.filter((item) => item.status === "published" && item.is_pinned) },
    { title: "Recent", items: current.filter((item) => item.status === "published" && !item.is_pinned) },
    { title: "Not sent yet", items: current.filter((item) => item.status !== "published") },
  ].filter((group) => group.items.length);

  function post(item: Announcement) {
    const audience = AUDIENCES[item.audience || "all_members"] || AUDIENCES.all_members;
    const sent = item.status === "published";
    const reach = item.delivery_count || 0;
    return (
      <article key={item.id} className={`post-card ${item.is_pinned && sent ? "is-pinned" : ""} ${sent ? "" : "is-unsent"}`}>
        <span className={`dash-feed-icon post-icon tone-${sent ? audience.tone : "slate"}`} aria-hidden="true">
          <span className="material-symbols-outlined">
            {item.status === "scheduled" ? "schedule" : sent ? audience.icon : "edit_note"}
          </span>
        </span>
        <div className="post-main">
          <h3>{item.title}</h3>
          <p className="post-byline" suppressHydrationWarning>
            {sent
              ? whenPosted(item.published_at || item.created_at)
              : item.status === "scheduled" && item.scheduled_for
                ? `Goes out ${dayAndTime(item.scheduled_for)}`
                : "Draft"}
          </p>
          <p className="post-body">{item.body}</p>
          <ul className="post-facts">
            <li>
              <span className="material-symbols-outlined" aria-hidden="true">
                visibility
              </span>
              {audience.label}
            </li>
            {sent ? (
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">
                  send
                </span>
                Sent to {reach} {reach === 1 ? "person" : "people"}
                {item.channels?.includes("email") ? ", in app and by email" : ", in app"}
              </li>
            ) : null}
          </ul>
        </div>
        <div className="post-actions">
          {sent ? (
            <button
              type="button"
              className="btn-ghost"
              disabled={loading}
              aria-label={`${item.is_pinned ? "Unpin" : "Pin"} ${item.title}`}
              onClick={() => updateAnnouncement(item.id, { is_pinned: !item.is_pinned })}
            >
              {item.is_pinned ? "Unpin" : "Pin"}
            </button>
          ) : (
            <button
              type="button"
              className="btn-ghost"
              disabled={loading}
              aria-label={`Publish ${item.title} now`}
              onClick={() => updateAnnouncement(item.id, { status: "published" })}
            >
              Publish now
            </button>
          )}
          <button
            type="button"
            className="btn-ghost"
            disabled={loading}
            aria-label={`Archive ${item.title}`}
            onClick={() => updateAnnouncement(item.id, { status: "archived" })}
          >
            Archive
          </button>
        </div>
      </article>
    );
  }

  return (
    <section className="page-stack">
      <header className="page-head">
        <p className="eyebrow">{workspace.name}</p>
        <h1>Announcements</h1>
        <p>
          {total} current{archivedCount ? ` · ${archivedCount} archived` : ""}
        </p>
      </header>

      {error ? <p className="form-error">{error}</p> : null}

      <section className="content-grid">
        <div className="post-feed">
          {groups.length === 0 ? (
            <article className="panel-card empty-state">
              <span className="material-symbols-outlined" aria-hidden="true">
                campaign
              </span>
              <h2>No announcements yet</h2>
              <p>Publish one and it will appear on the dashboard and your public page.</p>
            </article>
          ) : (
            groups.map((group) => (
              <section key={group.title} className="post-group">
                <h2>{group.title}</h2>
                {group.items.map(post)}
              </section>
            ))
          )}
          {pager}
        </div>

        <aside className="panel-card">
          <div className="card-head compact">
            <h2>New announcement</h2>
          </div>
          <form className="form-stack" onSubmit={publishAnnouncement}>
            <label>
              Title
              <input value={title} onChange={(event) => setTitle(event.target.value)} required />
            </label>
            <label>
              Message
              <textarea rows={6} value={body} onChange={(event) => setBody(event.target.value)} required />
            </label>
            <label>
              When
              <span className="select-shell">
                <select value={status} onChange={(event) => setStatus(event.target.value)}>
                  <option value="published">Publish now</option>
                  <option value="scheduled">Schedule</option>
                  <option value="draft">Save draft</option>
                </select>
                <span className="material-symbols-outlined" aria-hidden="true">
                  expand_more
                </span>
              </span>
            </label>
            {status === "scheduled" ? (
              <label>
                Scheduled for
                <input type="datetime-local" value={scheduledFor} onChange={(event) => setScheduledFor(event.target.value)} required />
              </label>
            ) : null}
            <label>
              Who should see it
              <span className="select-shell">
                <select value={audience} onChange={(event) => setAudience(event.target.value)}>
                  <option value="all_members">All members</option>
                  <option value="admins">Admins only</option>
                  <option value="general_members">General members</option>
                  <option value="paid_members">Members who have paid</option>
                  <option value="dues_defaulters">Members who owe dues</option>
                  <option value="roles">Specific roles</option>
                  <option value="levels">Specific levels</option>
                </select>
                <span className="material-symbols-outlined" aria-hidden="true">
                  expand_more
                </span>
              </span>
            </label>
            {audience === "roles" && roles.length ? (
              <div className="inline-checkbox-grid">
                {roles.map((role) => (
                  <label key={role.id} className="checkbox-row">
                    <input type="checkbox" checked={selectedRoleIds.includes(role.id)} onChange={(event) => toggleRole(role.id, event.target.checked)} />
                    {role.name}
                  </label>
                ))}
              </div>
            ) : null}
            {audience === "levels" ? (
              <label>
                Levels
                <input value={targetLevels} onChange={(event) => setTargetLevels(event.target.value)} placeholder="100, 200, 300 level" />
              </label>
            ) : null}
            <div className="inline-checkbox-grid">
              <label className="checkbox-row">
                <input type="checkbox" checked={channels.includes("in_app")} onChange={(event) => toggleChannel("in_app", event.target.checked)} />
                In-app
              </label>
              <label className="checkbox-row">
                <input type="checkbox" checked={channels.includes("email")} onChange={(event) => toggleChannel("email", event.target.checked)} />
                Email
              </label>
            </div>
            {channels.includes("email") && emails ? (
              <p className="muted-copy">
                {emails === "off" ? (
                  <>
                    Nobody will be emailed until you <Link href={`/${workspace.slug}/settings/my-google`}>connect your Google account</Link>.
                  </>
                ) : (
                  `Emails go out from ${emails === "quorum" ? "Quorum" : emails}.`
                )}
              </p>
            ) : null}
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={isPinned}
                onChange={(event) => setIsPinned(event.target.checked)}
              />
              Pin to the top
            </label>
            <button type="submit" className="btn-primary" disabled={loading}>
              {status === "scheduled" ? "Schedule" : status === "draft" ? "Save draft" : "Publish"}
            </button>
          </form>
        </aside>
      </section>
    </section>
  );
}
