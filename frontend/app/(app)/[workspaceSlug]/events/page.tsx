import Link from "next/link";

import EventCover from "@/components/events/event-cover";
import { eventDateParts, eventTypeLabel } from "@/lib/event-format";
import { serverApiGet } from "@/lib/server-api";

type Workspace = { id: number; slug: string; name: string };
type Event = {
  id: number;
  slug: string;
  title: string;
  event_type: string;
  starts_at: string;
  venue?: string;
  rsvp_count: number;
  thumbnail_url?: string | null;
};

export default async function EventsPage({ params }: { params: { workspaceSlug: string } }) {
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const events = await serverApiGet<Event[]>(`/workspaces/${workspace.id}/events`);

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Events</p>
          <h1>Events</h1>
          <p>{workspace.name}</p>
        </div>
        <Link href={`/${workspace.slug}/events/new`} className="btn-primary">
          <span className="material-symbols-outlined" aria-hidden="true">
            add
          </span>
          Create Event
        </Link>
      </header>

      {events.length === 0 ? (
        <article className="panel-card">
          <div className="empty-state">
            <span className="material-symbols-outlined" aria-hidden="true">
              event_busy
            </span>
            <h2>No events created yet</h2>
            <p>Publish your first event and its RSVP activity will appear here.</p>
          </div>
        </article>
      ) : (
        <div className="event-card-grid">
          {events.map((event) => {
            const date = eventDateParts(event.starts_at);
            return (
              <Link key={event.id} href={`/${workspace.slug}/events/${event.id}`} className={`event-card ${date?.isPast ? "is-past" : ""}`}>
                <EventCover
                  title={event.title}
                  slug={event.slug}
                  eventType={event.event_type}
                  startsAt={event.starts_at}
                  venue={event.venue}
                  hostName={workspace.name}
                  thumbnailUrl={event.thumbnail_url}
                />
                <div className="event-card-body">
                  <span className="event-card-date">
                    {date ? `${date.shortDate}${date.time ? ` · ${date.time}` : ""}` : event.starts_at}
                    {date?.isPast ? " · Ended" : ""}
                  </span>
                  <h3>{event.title}</h3>
                  <p>
                    {eventTypeLabel(event.event_type)} · {event.venue || "Venue TBD"}
                  </p>
                  <span className="event-card-rsvps">
                    <span className="material-symbols-outlined" aria-hidden="true">
                      group
                    </span>
                    {event.rsvp_count} {event.rsvp_count === 1 ? "RSVP" : "RSVPs"}
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </section>
  );
}
