"use client";

import { FormEvent, useState } from "react";

import AddToCalendar from "@/components/events/add-to-calendar";
import { apiPost } from "@/lib/api";

type Props = {
  workspaceSlug: string;
  eventSlug: string;
  title: string;
  startsAt: string;
  venue?: string | null;
  description?: string | null;
  path: string;
};

export default function PublicEventRsvpForm({ workspaceSlug, eventSlug, title, startsAt, venue, description, path }: Props) {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [confirmedName, setConfirmedName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await apiPost(`/public/w/${workspaceSlug}/e/${eventSlug}/rsvp`, {
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
      });
      setConfirmedName(fullName.trim().split(/\s+/)[0] || "you");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to RSVP.");
    } finally {
      setLoading(false);
    }
  }

  if (confirmedName) {
    return (
      <div className="event-rsvp-done">
        <span className="event-rsvp-done-icon material-symbols-outlined" aria-hidden="true">
          check
        </span>
        <h3>You&apos;re going, {confirmedName}!</h3>
        <p>Your spot is saved. Add it to your calendar so you don&apos;t miss it.</p>
        <AddToCalendar title={title} slug={eventSlug} startsAt={startsAt} venue={venue} description={description} path={path} compact />
      </div>
    );
  }

  return (
    <form className="event-rsvp-form" onSubmit={submit}>
      <label>
        <span>Your name</span>
        <input value={fullName} onChange={(event) => setFullName(event.target.value)} placeholder="e.g. Ada Obi" autoComplete="name" minLength={2} required />
      </label>
      <label>
        <span>Email</span>
        <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" autoComplete="email" required />
      </label>
      {error ? <p className="form-error">{error}</p> : null}
      <button className="btn-primary event-rsvp-submit" disabled={loading} type="submit">
        {loading ? "Saving your spot…" : "Count me in"}
      </button>
    </form>
  );
}
