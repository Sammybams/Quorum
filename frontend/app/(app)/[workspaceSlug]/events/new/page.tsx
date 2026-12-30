"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useState, use } from "react";

import BackLink from "@/components/back-link";
import CoverPicker from "@/components/events/cover-picker";
import EventCover from "@/components/events/event-cover";
import { apiGet, apiPost, apiPut } from "@/lib/api";

type Workspace = { id: number; slug: string; name: string };

function slugify(input: string) {
  return input
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9\s-]/g, "")
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 80);
}

export default function NewEventPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [eventType, setEventType] = useState("social");
  const [venue, setVenue] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [description, setDescription] = useState("");
  const [capacity, setCapacity] = useState("");
  const [locationUrl, setLocationUrl] = useState("");
  const [cover, setCover] = useState<string | null>(null);
  const [slugSeed] = useState(() => Date.now().toString(36));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);

    try {
      const workspace = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
      const created = await apiPost<{ id: number }, Record<string, unknown>>(`/workspaces/${workspace.id}/events`, {
        title: title.trim(),
        slug: `${slugify(title)}-${slugSeed}`,
        event_type: eventType,
        starts_at: [date, time].filter(Boolean).join(" "),
        venue: venue.trim() || undefined,
        location_url: locationUrl.trim() || undefined,
        description: description.trim() || undefined,
        capacity: Number(capacity) > 0 ? Number(capacity) : undefined,
        rsvp_enabled: true,
      });
      let query = "";
      if (cover) {
        try {
          await apiPut(`/workspaces/${workspace.id}/events/${created.id}/cover`, { data_url: cover });
        } catch {
          query = "?cover=failed";
        }
      }
      router.push(`/${workspace.slug}/events/${created.id}${query}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create event.");
      setLoading(false);
    }
  }

  return (
    <section className="page-stack">
      <BackLink href={`/${params.workspaceSlug}/events`} label="All events" />
      <header className="page-head">
        <p className="eyebrow">Events</p>
        <h1>Create new event</h1>
        <p>Set the details and a cover. You get a shareable page people can RSVP on.</p>
      </header>

      <div className="fund-grid">
        <article className="panel-card">
          <h2>Event details</h2>
          <form className="form-stack" onSubmit={onSubmit}>
            <label>
              Event title
              <input
                type="text"
                placeholder="Annual Department Dinner"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                required
              />
            </label>

            <div className="form-two">
              <label>
                Event type
                <select value={eventType} onChange={(event) => setEventType(event.target.value)}>
                  <option value="social">Social</option>
                  <option value="academic">Academic</option>
                  <option value="professional">Professional</option>
                  <option value="fundraiser">Fundraiser</option>
                </select>
              </label>
              <label>
                Venue
                <input
                  type="text"
                  placeholder="Main Hall"
                  value={venue}
                  onChange={(event) => setVenue(event.target.value)}
                />
              </label>
            </div>

            <div className="form-two">
              <label>
                Date
                <input type="date" value={date} onChange={(event) => setDate(event.target.value)} required />
              </label>
              <label>
                Time
                <input type="time" value={time} onChange={(event) => setTime(event.target.value)} />
              </label>
            </div>

            <label>
              <span>
                Map link <span className="label-optional">(optional)</span>
              </span>
              <input
                type="url"
                inputMode="url"
                placeholder="Paste a Google Maps link to the venue"
                value={locationUrl}
                onChange={(event) => setLocationUrl(event.target.value)}
              />
              <small className="field-hint">Shown as &ldquo;Open map&rdquo; on the event page. Leave it empty if the venue name is enough.</small>
            </label>

            <label>
              <span>
                Capacity <span className="label-optional">(optional)</span>
              </span>
              <input type="number" min="1" inputMode="numeric" placeholder="e.g. 150" value={capacity} onChange={(event) => setCapacity(event.target.value)} />
            </label>

            <label>
              Description
              <textarea
                rows={5}
                placeholder="Tell members what this event is about"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </label>

            {error ? <p className="form-error">{error}</p> : null}

            <div className="form-actions">
              <button type="button" className="btn-ghost" onClick={() => router.push(`/${params.workspaceSlug}/events`)} disabled={loading}>
                Cancel
              </button>
              <button className="btn-primary" type="submit" disabled={loading}>
                {loading ? "Creating..." : "Create Event"}
              </button>
            </div>
          </form>
        </article>

        <article className="panel-card event-new-preview">
          <div className="event-new-preview-head">
            <div>
              <h2>Cover</h2>
              <p className="muted-copy">This is how your event will look when shared. Upload a flyer, or keep the generated poster.</p>
            </div>
          </div>
          <EventCover
            title={title || "Your event title"}
            slug={`${slugify(title)}-${slugSeed}`}
            eventType={eventType}
            startsAt={date ? [date, time].filter(Boolean).join(" ") : null}
            venue={venue}
            previewSrc={cover}
          />
          <div className="event-admin-cover-actions">
            <CoverPicker label={cover ? "Change cover" : "Upload a flyer"} onPicked={setCover} onError={setError} className="btn-secondary" />
            {cover ? (
              <button type="button" className="btn-ghost" onClick={() => setCover(null)}>
                Use poster
              </button>
            ) : null}
          </div>
          <p className="muted-copy event-new-hint">Square images work best (1080 × 1080). JPG, PNG or WebP.</p>
        </article>
      </div>
    </section>
  );
}
