import type { Metadata } from "next";
import { notFound } from "next/navigation";
import VerifiedBadge from "@/components/verified-badge";
import { getPortalData, buildShortUrl } from "@/lib/api/links";
import { eventDateParts } from "@/lib/event-format";
import { forwardIfMoved } from "@/lib/moved-address";

const APP_URL = process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000";

export async function generateMetadata(props: { params: Promise<{ workspaceSlug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const data = await getPortalData(params.workspaceSlug).catch(() => null);
  if (!data) return {};

  const title = `${data.workspace.name} | Quorum`;
  const description = data.workspace.description || "Links, events, fundraising, and updates from this workspace.";
  const ogImage = `${APP_URL}/api/og/portal/${data.workspace.slug}`;

  return {
    title,
    description,
    openGraph: {
      title,
      description,
      type: "website",
      url: `${APP_URL}/portal/${data.workspace.slug}`,
      images: [{ url: ogImage, width: 1200, height: 630 }],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: [ogImage],
    },
  };
}

function whenText(startsAt: string) {
  const parts = eventDateParts(startsAt);
  return parts ? [parts.shortDate, parts.time].filter(Boolean).join(", ") : startsAt;
}

export default async function PortalPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = await props.params;
  const data = await getPortalData(params.workspaceSlug);
  if (!data) notFound();
  await forwardIfMoved(params.workspaceSlug, data.workspace.slug, (address) => `/portal/${address}`);
  const featuredAnnouncement = data.announcements.find((announcement) => announcement.is_pinned) || data.announcements[0];

  return (
    <main className="portal-page">
      <header className="portal-hero">
        <div>
          <h1>
            {data.workspace.name} <VerifiedBadge verified={data.workspace.verified} address={data.workspace.slug} />
          </h1>
          <p>{data.workspace.description || "Links, events and announcements, all in one place."}</p>
        </div>
      </header>

      {featuredAnnouncement ? (
        <section className="portal-feature">
          <span>{featuredAnnouncement.is_pinned ? "Pinned announcement" : "Latest announcement"}</span>
          <h2>{featuredAnnouncement.title}</h2>
          <p>{featuredAnnouncement.body}</p>
        </section>
      ) : null}

      <section className="portal-grid">
        <article className="portal-card">
          <div className="card-head compact">
            <h2>Quick links</h2>
            <span>{data.links.length}</span>
          </div>
          {data.links.length ? (
            <div className="portal-list">
              {data.links.map((link) => (
                <a key={link.slug} href={buildShortUrl(link.slug)}>
                  <span>{link.title || `/${link.slug}`}</span>
                </a>
              ))}
            </div>
          ) : (
            <p className="portal-empty">No links yet.</p>
          )}
        </article>

        <article className="portal-card">
          <div className="card-head compact">
            <h2>Upcoming events</h2>
            <span>{data.events.length}</span>
          </div>
          {data.events.length ? (
            <div className="portal-list">
              {data.events.map((event) => (
                <a key={event.slug} href={`/${data.workspace.slug}/e/${event.slug}`}>
                  <span>{event.title}</span>
                  <strong>{whenText(event.starts_at)}</strong>
                </a>
              ))}
            </div>
          ) : (
            <p className="portal-empty">No upcoming events.</p>
          )}
        </article>

        <article className="portal-card">
          <div className="card-head compact">
            <h2>Announcements</h2>
            <span>{data.announcements.length}</span>
          </div>
          {data.announcements.length ? (
            <div className="portal-announcements">
              {data.announcements.map((announcement) => (
                <div key={`${announcement.title}-${announcement.published_at || ""}`}>
                  <strong>{announcement.title}</strong>
                  <p>{announcement.body}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="portal-empty">No announcements have been posted yet.</p>
          )}
        </article>
      </section>
    </main>
  );
}
