import type { CSSProperties } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import BrandWordmark from "@/components/brand-wordmark";
import AddToCalendar from "@/components/events/add-to-calendar";
import EventCover from "@/components/events/event-cover";
import ShareEventButton from "@/components/events/share-event-button";
import PublicEventRsvpForm from "@/components/public/rsvp-form";
import VerifiedBadge from "@/components/verified-badge";
import { eventPath } from "@/lib/app-url";
import { forwardIfMoved } from "@/lib/moved-address";
import { getWorkspaceEvent } from "@/lib/api/events";
import { coverUrl, eventDateParts, posterPalette } from "@/lib/event-format";

const APP_URL = process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000";

export async function generateMetadata(props: { params: Promise<{ workspaceSlug: string; eventSlug: string }> }): Promise<Metadata> {
  const params = await props.params;
  const event = await getWorkspaceEvent(params.workspaceSlug, params.eventSlug).catch(() => null);
  if (!event) return {};

  const title = `${event.title} | ${event.workspace_name}`;
  const description = event.description || `${event.workspace_name} event on Quorum.`;
  const ogImage = coverUrl(event.thumbnail_url) || `${APP_URL}/api/og/event/${event.slug}?w=${event.workspace_slug}`;

  return {
    title,
    description,
    openGraph: {
      title,
      description,
      type: "website",
      url: `${APP_URL}${event.path}`,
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

export default async function PublicEventPage(props: { params: Promise<{ workspaceSlug: string; eventSlug: string }> }) {
  const params = await props.params;
  const event = await getWorkspaceEvent(params.workspaceSlug, params.eventSlug);
  if (!event) notFound();
  await forwardIfMoved(params.workspaceSlug, event.workspace_slug, (address) => eventPath(address, event.slug));

  const date = eventDateParts(event.starts_at);
  const cover = coverUrl(event.thumbnail_url);
  const { deep, bright } = posterPalette(event.slug || event.title);
  const ended = Boolean(date?.isPast);
  const backdrop = {
    "--event-wash-a": deep,
    "--event-wash-b": bright,
    ...(cover ? { "--event-wash-image": `url("${cover}")` } : {}),
  } as CSSProperties;

  return (
    <main className="event-public" style={backdrop}>
      <div className={`event-public-wash ${cover ? "has-image" : ""}`} aria-hidden="true" />

      <nav className="event-public-nav">
        <Link href="/" aria-label="Quorum home">
          <BrandWordmark className="event-public-brand" />
        </Link>
        <ShareEventButton title={event.title} path={event.path} />
      </nav>

      <div className="event-public-layout">
        <aside className="event-public-side">
          <EventCover
            className="event-public-cover"
            title={event.title}
            slug={event.slug}
            eventType={event.event_type}
            startsAt={event.starts_at}
            venue={event.venue}
            hostName={event.workspace_name}
            thumbnailUrl={event.thumbnail_url}
          />
          <div className="event-host-card">
            <span className="event-host-avatar" aria-hidden="true">
              {event.workspace_name.slice(0, 1).toUpperCase()}
            </span>
            <div>
              <small>Hosted by</small>
              <strong>
                {event.workspace_name} <VerifiedBadge verified={event.verified} address={event.workspace_slug} />
              </strong>
            </div>
          </div>
          {event.rsvp_count > 0 ? (
            <p className="event-going">
              <span className="material-symbols-outlined" aria-hidden="true">
                group
              </span>
              {event.rsvp_count} {event.rsvp_count === 1 ? "person is" : "people are"} going
            </p>
          ) : null}
        </aside>

        <article className="event-public-main">
          <h1>{event.title}</h1>

          <div className="event-fact-rows">
            <div className="event-fact-row">
              <span className="event-date-tile" aria-hidden="true">
                <small>{date?.month || "TBA"}</small>
                <strong>{date?.day || "–"}</strong>
              </span>
              <div>
                <strong>{date?.longDate || event.starts_at || "Date to be announced"}</strong>
                <span>
                  {date?.time ? `${date.time} – ${date.endTime} (WAT)` : "Time to be announced"}
                </span>
              </div>
            </div>
            <div className="event-fact-row">
              <span className="event-fact-icon material-symbols-outlined" aria-hidden="true">
                location_on
              </span>
              <div>
                <strong>{event.venue || (event.location_url ? "Location" : "Venue to be announced")}</strong>
                {/* Only link out when the organisers added a map link themselves. */}
                {event.location_url ? (
                  <a href={event.location_url} target="_blank" rel="noopener noreferrer nofollow">
                    Open map
                    <span className="material-symbols-outlined" aria-hidden="true">
                      arrow_outward
                    </span>
                  </a>
                ) : event.venue ? null : (
                  <span>The organisers will share the location soon.</span>
                )}
              </div>
            </div>
          </div>

          <section className="event-register-card">
            {ended ? (
              <>
                <h2>This event has ended</h2>
                <p>
                  Thanks to everyone who came. Follow {event.workspace_name} for what&apos;s next.
                </p>
              </>
            ) : event.rsvp_enabled ? (
              <>
                <h2>Registration</h2>
                <p>Let {event.workspace_name} know you&apos;re coming. It takes a few seconds.</p>
                <PublicEventRsvpForm
                  workspaceSlug={event.workspace_slug}
                  eventSlug={event.slug}
                  title={event.title}
                  startsAt={event.starts_at}
                  venue={event.venue}
                  description={event.description}
                  path={event.path}
                />
              </>
            ) : (
              <>
                <h2>Registration is closed</h2>
                <p>The organisers aren&apos;t taking RSVPs for this event.</p>
              </>
            )}
          </section>

          <section className="event-about">
            <h2>About this event</h2>
            <p>{event.description || `${event.workspace_name} will share more details about this event soon.`}</p>
          </section>

          {ended ? null : (
            <AddToCalendar
              title={event.title}
              slug={event.slug}
              startsAt={event.starts_at}
              venue={event.venue}
              description={event.description}
              path={event.path}
            />
          )}
        </article>
      </div>

      <footer className="event-public-footer">
        Event page powered by <Link href="/">Quorum</Link>
      </footer>
    </main>
  );
}
