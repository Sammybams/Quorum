import type { CSSProperties } from "react";
import Link from "next/link";

import { serverApiGet } from "@/lib/server-api";
import { coverUrl, eventDateParts, eventTypeLabel, posterPalette } from "@/lib/event-format";
import DashboardGreeting from "./dashboard-greeting";

type DashboardEvent = {
  id: number;
  title: string;
  slug: string;
  event_type: string;
  starts_at: string;
  venue?: string | null;
  rsvp_count: number;
  thumbnail_url?: string | null;
};

type Activity = Overview["recent_activity"][number];

type Overview = {
  workspace: { id: number; name: string; slug: string; description?: string };
  counts: {
    members: number;
    dues_cycles: number;
    events: number;
    campaigns: number;
    links: number;
    reports: number;
    paid_members: number;
    pending_members: number;
    tasks: number;
    pending_tasks: number;
    meetings: number;
  };
  recent_events: DashboardEvent[];
  upcoming_events?: DashboardEvent[];
  active_campaigns: Array<{
    id: number;
    name: string;
    target_amount: number;
    raised_amount: number;
    status: string;
  }>;
  dues_cycles: Array<{ id: number; name: string; amount: number; deadline?: string | null }>;
  links: Array<{ id: number; slug: string; click_count: number; is_active: boolean }>;
  announcements: Array<{
    id: number;
    title: string;
    body: string;
    status: string;
    is_pinned: boolean;
    published_at?: string | null;
  }>;
  recent_activity: Array<{
    type: string;
    title: string;
    description: string;
    created_at: string;
    entity_id?: number | null;
    actor?: string | null;
    amount?: number | null;
    status?: string | null;
  }>;
  latest_report?: {
    id: number;
    title: string;
    period_label?: string | null;
    status: string;
    overall_score?: number | null;
    overall_grade?: string | null;
    generated_at?: string | null;
  } | null;
};

export default async function DashboardPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = await props.params;
  // 401 -> session refresh redirect, 404 -> not-found page (handled inside serverApiGet).
  const overview = await serverApiGet<Overview>(`/workspaces/slug/${params.workspaceSlug}/overview`);

  const { workspace, counts } = overview;
  const base = `/${workspace.slug}`;
  const activeCampaign = overview.active_campaigns.find((campaign) => campaign.status === "active") || null;
  const duesPercent = counts.members > 0 ? Math.round((counts.paid_members / counts.members) * 100) : 0;
  const campaignProgress = activeCampaign
    ? Math.min(100, Math.round((activeCampaign.raised_amount / Math.max(activeCampaign.target_amount, 1)) * 100))
    : 0;
  // The API filters by date; this also drops one that finished earlier today.
  const upcoming = (overview.upcoming_events || []).filter((event) => !eventDateParts(event.starts_at)?.isPast);
  const report = overview.latest_report;
  const now = Date.now();

  const metrics = [
    {
      href: `${base}/members`,
      icon: "group",
      label: "Total members",
      value: String(counts.members),
      note: counts.members <= 1 ? "Add your first members" : "Open the registry",
      primary: true,
    },
    {
      href: `${base}/dues`,
      icon: "payments",
      label: "Dues paid",
      value: `${duesPercent}%`,
      note: counts.pending_members > 0 ? `${counts.pending_members} still to pay` : "Everyone is up to date",
      progress: duesPercent,
    },
    {
      href: `${base}/events`,
      icon: "event",
      label: "Upcoming events",
      value: String(upcoming.length),
      note: `${counts.events} in total`,
    },
    {
      href: `${base}/tasks`,
      icon: "checklist",
      label: "Open tasks",
      value: String(counts.pending_tasks),
      note: `${counts.tasks} tracked`,
    },
    {
      href: `${base}/reports`,
      icon: "analytics",
      label: "Reports",
      value: String(counts.reports),
      note: report?.overall_grade ? `Latest: ${report.overall_grade}` : "Generate your first audit",
    },
    {
      href: `${base}/campaigns`,
      icon: "volunteer_activism",
      label: "Campaign",
      value: activeCampaign ? `${campaignProgress}%` : "–",
      note: activeCampaign?.name || "No active campaign",
      progress: activeCampaign ? campaignProgress : undefined,
    },
  ];

  return (
    <section className="page-stack">
      {counts.pending_members > 0 ? (
        <div className="alert-banner">
          <span className="alert-text">
            {counts.pending_members} {counts.pending_members === 1 ? "member has" : "members have"} not paid dues yet.
          </span>
          <Link href={`${base}/dues`} className="alert-link">
            View report
          </Link>
        </div>
      ) : null}

      <DashboardGreeting workspaceName={workspace.name} workspaceDescription={workspace.description} />

      {counts.members <= 1 && counts.events === 0 && counts.campaigns === 0 ? (
        <section className="onboarding-panel">
          <div>
            <p className="eyebrow">Fresh workspace</p>
            <h2>Start with the essentials</h2>
            <p>Add your first members, schedule events, set dues, and launch campaigns when this community is ready.</p>
          </div>
          <div className="onboarding-actions">
            <Link href={`${base}/members`} className="btn-primary">
              Add members
            </Link>
            <Link href={`${base}/events/new`} className="btn-secondary">
              Create event
            </Link>
          </div>
        </section>
      ) : null}

      <section className="metrics-grid dash-metrics">
        {metrics.map((metric) => (
          <Link key={metric.label} href={metric.href} className={`metric-card is-link ${metric.primary ? "primary" : ""}`}>
            <span className="metric-card-top">
              <small>{metric.label}</small>
              <span className="metric-icon material-symbols-outlined" aria-hidden="true">
                {metric.icon}
              </span>
            </span>
            <strong>{metric.value}</strong>
            {metric.progress !== undefined ? (
              <span className="metric-progress" aria-hidden="true">
                <span style={{ width: `${metric.progress}%` }} />
              </span>
            ) : null}
            <p>
              {metric.note}
              <span className="metric-arrow material-symbols-outlined" aria-hidden="true">
                arrow_forward
              </span>
            </p>
          </Link>
        ))}
      </section>

      <section className="dash-main">
        <article className="panel-card dash-events">
          <div className="card-head">
            <div>
              <p className="eyebrow">Calendar</p>
              <h2>Upcoming events</h2>
            </div>
            <Link href={`${base}/events`} className="subtle-link">
              All events
            </Link>
          </div>
          {upcoming.length === 0 ? (
            <EmptyBlock
              icon="event_upcoming"
              title={counts.events > 0 ? "Nothing coming up" : "No events yet"}
              text={counts.events > 0 ? "Your past events are on the Events page. Schedule the next one." : "Create your first event and it will appear here."}
              action={{ href: `${base}/events/new`, label: "Create event" }}
            />
          ) : (
            <div className="dash-event-list">
              {upcoming.map((event) => {
                const date = eventDateParts(event.starts_at);
                const cover = coverUrl(event.thumbnail_url);
                const { deep, bright } = posterPalette(event.slug || event.title);
                const thumbStyle = (
                  cover ? { backgroundImage: `url("${cover}")` } : { backgroundImage: `linear-gradient(140deg, ${deep}, ${bright})` }
                ) as CSSProperties;
                return (
                  <Link key={event.id} href={`${base}/events/${event.id}`} className="dash-event">
                    <span className="dash-event-thumb" style={thumbStyle} aria-hidden="true">
                      <small>{date?.month || "TBA"}</small>
                      <strong>{date?.day || "–"}</strong>
                    </span>
                    <span className="dash-event-body">
                      <strong>{event.title}</strong>
                      <span>
                        {[date?.shortDate, date?.time, event.venue].filter(Boolean).join(" · ") || event.starts_at}
                      </span>
                    </span>
                    <span className="dash-event-meta">
                      <span className="dash-chip">{eventTypeLabel(event.event_type)}</span>
                      <span>
                        {event.rsvp_count} {event.rsvp_count === 1 ? "RSVP" : "RSVPs"}
                      </span>
                    </span>
                  </Link>
                );
              })}
            </div>
          )}
          <nav className="dash-quick" aria-label="Quick actions">
            {[
              { href: `${base}/events/new`, icon: "add_circle", label: "Create event" },
              { href: `${base}/meetings/new`, icon: "groups", label: "Schedule meeting" },
              { href: `${base}/dues`, icon: "payments", label: "Record dues" },
              { href: `${base}/announcements`, icon: "campaign", label: "Post announcement" },
            ].map((action) => (
              <Link key={action.label} href={action.href} className="dash-quick-link">
                <span className="material-symbols-outlined" aria-hidden="true">
                  {action.icon}
                </span>
                {action.label}
              </Link>
            ))}
          </nav>
        </article>

        <article className="panel-card dash-activity">
          <div className="card-head">
            <div>
              <p className="eyebrow">Latest</p>
              <h2>Recent activity</h2>
            </div>
          </div>
          {overview.recent_activity.length === 0 ? (
            <EmptyBlock icon="history" title="No activity yet" text="Payments, events, meetings and announcements will show up here." />
          ) : (
            <ol className="dash-feed">
              {overview.recent_activity.map((item, index) => {
                const look = activityLook(item, base);
                return (
                  <li key={`${item.type}-${item.entity_id ?? index}-${index}`}>
                    <Link href={look.href} className="dash-feed-item">
                      <span className={`dash-feed-icon tone-${look.tone}`} aria-hidden="true">
                        <span className="material-symbols-outlined">{look.icon}</span>
                      </span>
                      <span className="dash-feed-body">
                        <strong>{look.headline}</strong>
                        <span>{look.detail}</span>
                      </span>
                      <time dateTime={item.created_at} title={absoluteTime(item.created_at)}>
                        {relativeTime(item.created_at, now)}
                      </time>
                    </Link>
                  </li>
                );
              })}
            </ol>
          )}
        </article>
      </section>

      <section className="dash-tiles">
        <article className="panel-card">
          <div className="card-head compact">
            <h2>Fundraising</h2>
            <Link href={`${base}/campaigns`} className="subtle-link">
              Open
            </Link>
          </div>
          {activeCampaign ? (
            <Link href={`${base}/campaigns`} className="dash-row-link campaign-widget">
              <strong>{activeCampaign.name}</strong>
              <p>
                NGN {activeCampaign.raised_amount.toLocaleString()} of NGN {activeCampaign.target_amount.toLocaleString()}
              </p>
              <div className="progress-track">
                <span style={{ width: `${campaignProgress}%` }} />
              </div>
            </Link>
          ) : (
            <EmptyBlock icon="volunteer_activism" title="No campaign" text="Create a campaign when fundraising begins." />
          )}
        </article>

        <article className="panel-card">
          <div className="card-head compact">
            <h2>Dues cycles</h2>
            <Link href={`${base}/dues`} className="subtle-link">
              Open
            </Link>
          </div>
          {overview.dues_cycles.length === 0 ? (
            <EmptyBlock icon="receipt_long" title="No dues yet" text="Set dues before tracking payments." />
          ) : (
            <div className="dash-rows">
              {overview.dues_cycles.map((cycle) => (
                <Link key={cycle.id} href={`${base}/dues?open=${cycle.id}`} className="dash-row">
                  <span>
                    <strong>{cycle.name}</strong>
                    <small>{cycle.deadline ? `Due ${formatDay(cycle.deadline)}` : "No deadline"}</small>
                  </span>
                  <em>NGN {cycle.amount.toLocaleString()}</em>
                </Link>
              ))}
            </div>
          )}
        </article>

        <article className="panel-card">
          <div className="card-head compact">
            <h2>Audit reports</h2>
            <Link href={`${base}/reports`} className="subtle-link">
              Open
            </Link>
          </div>
          {report ? (
            <Link href={`${base}/reports`} className="dash-report">
              <span className={`dash-grade ${(report.overall_grade || "").length > 2 ? "is-word" : ""}`}>{report.overall_grade || "–"}</span>
              <span>
                <strong>{report.title}</strong>
                <small>
                  {report.overall_score != null ? `${report.overall_score.toFixed(1)} / 10` : report.status}
                  {report.period_label ? ` · ${report.period_label}` : ""}
                </small>
              </span>
            </Link>
          ) : (
            <EmptyBlock icon="analytics" title="No audit report yet" text="Generate a report to review the semester in one document." />
          )}
        </article>

        <article className="panel-card">
          <div className="card-head compact">
            <h2>Announcements</h2>
            <Link href={`${base}/announcements`} className="subtle-link">
              Open
            </Link>
          </div>
          {overview.announcements.length === 0 ? (
            <EmptyBlock icon="campaign" title="No announcements" text="Publish updates for members and portal visitors." />
          ) : (
            <div className="dash-rows">
              {overview.announcements.map((announcement) => (
                <Link key={announcement.id} href={`${base}/announcements`} className="dash-row">
                  <span>
                    <strong>{announcement.title}</strong>
                    <small>
                      {announcement.is_pinned ? "Pinned · " : ""}
                      {announcement.published_at ? formatDay(announcement.published_at) : "Published"}
                    </small>
                  </span>
                  {announcement.is_pinned ? (
                    <span className="material-symbols-outlined dash-pin" aria-label="Pinned">
                      push_pin
                    </span>
                  ) : null}
                </Link>
              ))}
            </div>
          )}
        </article>
      </section>
    </section>
  );
}

function activityLook(item: Activity, base: string) {
  const id = item.entity_id;
  switch (item.type) {
    case "dues_payment": {
      const who = item.actor || "A member";
      const amount = item.amount != null ? `NGN ${item.amount.toLocaleString()}` : "dues";
      const pending = item.status && item.status !== "paid";
      return {
        href: `${base}/dues`,
        icon: pending ? "hourglass_top" : "payments",
        tone: pending ? "amber" : "green",
        headline: pending ? `${who} submitted ${amount}` : `${who} paid ${amount}`,
        detail: `${item.title}${pending ? " · awaiting confirmation" : ""}`,
      };
    }
    case "event":
      return {
        href: id ? `${base}/events/${id}` : `${base}/events`,
        icon: "event",
        tone: "blue",
        headline: item.title,
        detail: `Event created · ${item.description}`,
      };
    case "meeting": {
      const when = eventDateParts(item.description);
      return {
        href: id ? `${base}/meetings/${id}` : `${base}/meetings`,
        icon: "groups",
        tone: "violet",
        headline: item.title,
        detail: when ? `Meeting · ${[when.shortDate, when.time].filter(Boolean).join(", ")}` : "Meeting",
      };
    }
    case "announcement":
      return {
        href: `${base}/announcements`,
        icon: "campaign",
        tone: "rose",
        headline: item.title,
        detail: `Announcement · ${item.description}`,
      };
    case "report":
      return {
        href: `${base}/reports`,
        icon: "analytics",
        tone: "slate",
        headline: item.title,
        detail: item.description,
      };
    default:
      return { href: base + "/dashboard", icon: "bolt", tone: "slate", headline: item.title, detail: item.description };
  }
}

// API timestamps are UTC without a zone suffix.
function toDate(value: string) {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`);
}

function relativeTime(value: string, now: number) {
  const date = toDate(value);
  const seconds = Math.round((now - date.getTime()) / 1000);
  if (Number.isNaN(seconds)) return "";
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return formatDay(value);
}

function absoluteTime(value: string) {
  return toDate(value).toLocaleString("en-GB", { timeZone: "Africa/Lagos", dateStyle: "medium", timeStyle: "short" });
}

function formatDay(value: string) {
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00Z`) : toDate(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { timeZone: "Africa/Lagos", day: "numeric", month: "short", year: "numeric" });
}

function EmptyBlock({
  icon,
  title,
  text,
  action,
}: {
  icon: string;
  title: string;
  text: string;
  action?: { href: string; label: string };
}) {
  return (
    <div className="empty-block">
      <span className="material-symbols-outlined" aria-hidden="true">
        {icon}
      </span>
      <h3>{title}</h3>
      <p>{text}</p>
      {action ? (
        <Link href={action.href} className="btn-secondary">
          {action.label}
        </Link>
      ) : null}
    </div>
  );
}
