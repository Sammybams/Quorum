"use client";

import { FormEvent, useState } from "react";

import { apiPatch } from "@/lib/api";
import { eventDateParts, splitEventStart } from "@/lib/event-format";

export type EditableEvent = {
  id: number;
  title: string;
  event_type: string;
  starts_at: string;
  venue?: string | null;
  location_url?: string | null;
  description?: string | null;
  rsvp_enabled: boolean;
  capacity?: number | null;
};

const EVENT_TYPES = [
  ["social", "Social"],
  ["academic", "Academic"],
  ["professional", "Professional"],
  ["fundraiser", "Fundraiser"],
  ["town_hall", "Town hall"],
  ["review", "Review"],
];

type Props = {
  workspaceId: number;
  event: EditableEvent;
  onClose: () => void;
  onSaved: (event: EditableEvent) => void;
};

export default function EditEventModal({ workspaceId, event, onClose, onSaved }: Props) {
  const start = splitEventStart(event.starts_at);
  const [title, setTitle] = useState(event.title);
  const [eventType, setEventType] = useState(event.event_type);
  const [date, setDate] = useState(start.date);
  const [time, setTime] = useState(start.time);
  const [venue, setVenue] = useState(event.venue || "");
  const [locationUrl, setLocationUrl] = useState(event.location_url || "");
  const [capacity, setCapacity] = useState(event.capacity ? String(event.capacity) : "");
  const [description, setDescription] = useState(event.description || "");
  const [rsvpEnabled, setRsvpEnabled] = useState(event.rsvp_enabled);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const datePassed = Boolean(date && eventDateParts([date, time].filter(Boolean).join(" "))?.isPast);

  const types = EVENT_TYPES.some(([value]) => value === event.event_type)
    ? EVENT_TYPES
    : [...EVENT_TYPES, [event.event_type, event.event_type]];

  async function save(submit: FormEvent<HTMLFormElement>) {
    submit.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await apiPatch<EditableEvent, Record<string, unknown>>(`/workspaces/${workspaceId}/events/${event.id}`, {
        title: title.trim(),
        event_type: eventType,
        starts_at: [date, time].filter(Boolean).join(" "),
        venue: venue.trim(),
        location_url: locationUrl.trim(),
        // null clears the limit; the API rejects 0.
        capacity: Number(capacity) > 0 ? Number(capacity) : null,
        description: description.trim(),
        rsvp_enabled: rsvpEnabled,
      });
      onSaved(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save the event.");
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section
        className="modal-card event-edit-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="edit-event-title"
        onClick={(click) => click.stopPropagation()}
      >
        <div className="card-head compact">
          <div>
            <p className="eyebrow">Event</p>
            <h2 id="edit-event-title">Edit details</h2>
          </div>
          <button type="button" className="icon-button" aria-label="Close" onClick={onClose}>
            <span className="material-symbols-outlined" aria-hidden="true">
              close
            </span>
          </button>
        </div>

        <form className="form-stack" onSubmit={save}>
          <label>
            Title
            <input value={title} onChange={(input) => setTitle(input.target.value)} required minLength={2} />
          </label>
          <div className="form-two">
            <label>
              Date
              <input type="date" value={date} onChange={(input) => setDate(input.target.value)} required />
            </label>
            <label>
              Time
              <input type="time" value={time} onChange={(input) => setTime(input.target.value)} />
            </label>
          </div>
          <div className="form-two">
            <label>
              Venue
              <input value={venue} onChange={(input) => setVenue(input.target.value)} placeholder="e.g. Main Auditorium, Faculty of Engineering" />
            </label>
            <label>
              Event type
              <select value={eventType} onChange={(input) => setEventType(input.target.value)}>
                {types.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            <span>
              Map link <span className="label-optional">(optional)</span>
            </span>
            <input
              type="url"
              inputMode="url"
              value={locationUrl}
              onChange={(input) => setLocationUrl(input.target.value)}
              placeholder="Paste a Google Maps link to the venue"
            />
            <small className="field-hint">Shown as &ldquo;Open map&rdquo; on the public page. Leave empty to show the venue name only.</small>
          </label>
          <label>
            <span>
              Capacity <span className="label-optional">(optional)</span>
            </span>
            <input type="number" min="1" inputMode="numeric" value={capacity} onChange={(input) => setCapacity(input.target.value)} placeholder="No limit" />
          </label>
          <label>
            Description
            <textarea rows={4} value={description} onChange={(input) => setDescription(input.target.value)} />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={rsvpEnabled} onChange={(input) => setRsvpEnabled(input.target.checked)} />
            <span>
              <strong>Accept RSVPs</strong>
              <small>Turn off to close registration on the public page.</small>
            </span>
          </label>
          {datePassed ? (
            <p className="status-note is-warning">
              This date has already passed, so the public page will show the event as ended and won&apos;t take RSVPs. Pick a future date to
              reopen it.
            </p>
          ) : null}

          {error ? <p className="form-error">{error}</p> : null}
          <div className="form-actions">
            <button type="button" className="btn-ghost" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
