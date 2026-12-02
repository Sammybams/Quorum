import type { Metadata } from "next";
import { notFound } from "next/navigation";
import BrandWordmark from "@/components/brand-wordmark";
import { getWorkspaceEvent, formatEventDate } from "@/lib/api/events";
import PublicEventRsvpForm from "@/components/public/rsvp-form";

const APP_URL = process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000";

export async function generateMetadata({ params }: { params: { workspaceSlug: string; eventSlug: string } }): Promise<Metadata> {
  const event = await getWorkspaceEvent(params.workspaceSlug, params.eventSlug);
  if (!event) return {};

  const title = `${event.title} | ${event.workspace_name}`;
  const description = event.description || `${event.workspace_name} event on Quorum.`;
  const ogImage = event.thumbnail_url || `${APP_URL}/api/og/event/${event.slug}?w=${event.workspace_slug}`;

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

export default async function PublicEventPage({ params }: { params: { workspaceSlug: string; eventSlug: string } }) {
  const event = await getWorkspaceEvent(params.workspaceSlug, params.eventSlug);
  if (!event) notFound();

  return (
    <main className="donation-page">
      <nav className="donation-nav">
        <BrandWordmark />
        <a href={`/portal/${event.workspace_slug}`}>{event.workspace_name}</a>
      </nav>

      <section className="donation-grid">
        <div className="donation-hero">
          <p className="eyebrow">Event</p>
          <h1>{event.title}</h1>
          <div className="donation-progress-card event-facts">
            <div>
              <span>Date</span>
              <strong>{formatEventDate(event.starts_at)}</strong>
            </div>
            <div>
              <span>Venue</span>
              <strong>{event.venue || "To be announced"}</strong>
            </div>
            <div>
              <span>Going</span>
              <strong>{event.rsvp_count}</strong>
            </div>
          </div>
          <p>{event.description || `Hosted by ${event.workspace_name}.`}</p>
        </div>

        <div className="donation-card">
          <p className="eyebrow">RSVP</p>
          <h2>{event.rsvp_enabled ? "Save your spot" : "RSVP is closed"}</h2>
          {event.rsvp_enabled ? (
            <>
              <p>Let {event.workspace_name} know you are coming.</p>
              <PublicEventRsvpForm workspaceSlug={event.workspace_slug} eventSlug={event.slug} />
            </>
          ) : (
            <p>The organisers are not taking RSVPs for this event.</p>
          )}
        </div>
      </section>
    </main>
  );
}
