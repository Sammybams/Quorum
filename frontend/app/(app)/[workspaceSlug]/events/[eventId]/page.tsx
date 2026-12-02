"use client";

import { useEffect, useMemo, useState } from "react";

import BackLink from "@/components/back-link";
import CoverPicker from "@/components/events/cover-picker";
import EditEventModal from "@/components/events/edit-event-modal";
import EventCover from "@/components/events/event-cover";
import { apiDelete, apiGet, apiPost, apiPut, refreshPublicEvent } from "@/lib/api";
import { appOrigin, eventPath } from "@/lib/app-url";
import { eventDateParts, eventTypeLabel } from "@/lib/event-format";

type Workspace = { id: number; slug: string; name: string };
type Attendee = {
  id: number;
  member_id?: number | null;
  full_name: string;
  email: string;
  status: string;
  rsvp_at: string;
  checked_in_at?: string | null;
};
type EventDetail = {
  slug: string;
  id: number;
  title: string;
  event_type: string;
  starts_at: string;
  venue?: string | null;
  location_url?: string | null;
  description?: string | null;
  rsvp_enabled: boolean;
  capacity?: number | null;
  thumbnail_url?: string | null;
  rsvp_count: number;
  attendees: Attendee[];
  can_view_attendees?: boolean;
};
type Filter = "all" | "waiting" | "in";

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

function timeOf(value?: string | null) {
  if (!value) return "";
  const date = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export default function EventDetailPage({ params }: { params: { workspaceSlug: string; eventId: string } }) {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [event, setEvent] = useState<EventDetail | null>(null);
  const [workingId, setWorkingId] = useState<number | null>(null);
  const [coverBusy, setCoverBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(false);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        setEvent(await apiGet<EventDetail>(`/workspaces/${found.id}/events/${params.eventId}`));
        if (new URLSearchParams(window.location.search).get("cover") === "failed") {
          setError("The event was created, but the cover didn't upload. Try Upload cover again.");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load event.");
      }
    }
    load();
  }, [params.eventId, params.workspaceSlug]);

  const attendees = useMemo(() => event?.attendees ?? [], [event]);
  const checkedIn = attendees.filter((attendee) => attendee.checked_in_at).length;
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return attendees.filter((attendee) => {
      if (filter === "in" && !attendee.checked_in_at) return false;
      if (filter === "waiting" && attendee.checked_in_at) return false;
      return !needle || attendee.full_name.toLowerCase().includes(needle) || attendee.email.toLowerCase().includes(needle);
    });
  }, [attendees, filter, query]);

  async function checkIn(attendeeId: number) {
    if (!workspace || !event) return;
    setWorkingId(attendeeId);
    setError(null);
    try {
      const updated = await apiPost<{ id: number; checked_in_at?: string | null; status: string }, Record<string, never>>(
        `/workspaces/${workspace.id}/events/${event.id}/check-in/${attendeeId}`,
        {},
      );
      setEvent((current) =>
        current
          ? {
              ...current,
              attendees: current.attendees.map((attendee) =>
                attendee.id === attendeeId ? { ...attendee, checked_in_at: updated.checked_in_at || attendee.checked_in_at, status: updated.status } : attendee,
              ),
            }
          : current,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to check attendee in.");
    } finally {
      setWorkingId(null);
    }
  }

  async function uploadCover(dataUrl: string) {
    if (!workspace || !event) return;
    setCoverBusy(true);
    setError(null);
    try {
      const updated = await apiPut<{ thumbnail_url?: string | null }, { data_url: string }>(
        `/workspaces/${workspace.id}/events/${event.id}/cover`,
        { data_url: dataUrl },
      );
      setEvent((current) => (current ? { ...current, thumbnail_url: updated.thumbnail_url } : current));
      refreshPublicEvent(workspace.id, event.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to upload the cover.");
    } finally {
      setCoverBusy(false);
    }
  }

  async function removeCover() {
    if (!workspace || !event || !window.confirm("Remove the cover? The event will use its generated poster.")) return;
    setCoverBusy(true);
    setError(null);
    try {
      await apiDelete(`/workspaces/${workspace.id}/events/${event.id}/cover`);
      setEvent((current) => (current ? { ...current, thumbnail_url: null } : current));
      refreshPublicEvent(workspace.id, event.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to remove the cover.");
    } finally {
      setCoverBusy(false);
    }
  }

  if (!workspace || !event) {
    return (
      <section className="page-stack">
        <article className="panel-card">
          <p>{error || "Loading event…"}</p>
        </article>
      </section>
    );
  }

  const date = eventDateParts(event.starts_at);
  const publicPath = eventPath(workspace.slug, event.slug);
  const capacity = event.capacity || 0;
  const fill = capacity ? Math.min(100, Math.round((event.rsvp_count / capacity) * 100)) : 0;
  const checkInRate = attendees.length ? Math.round((checkedIn / attendees.length) * 100) : 0;

  return (
    <section className="page-stack event-admin">
      <BackLink href={`/${workspace.slug}/events`} label="All events" />

      <header className="event-admin-hero">
        <div className="event-admin-cover">
          <EventCover
            title={event.title}
            slug={event.slug}
            eventType={event.event_type}
            startsAt={event.starts_at}
            venue={event.venue}
            hostName={workspace.name}
            thumbnailUrl={event.thumbnail_url}
          />
          <div className="event-admin-cover-actions">
            <CoverPicker
              label={event.thumbnail_url ? "Change cover" : "Upload cover"}
              onPicked={uploadCover}
              onError={setError}
              disabled={coverBusy}
              className="btn-secondary"
            />
            {event.thumbnail_url ? (
              <button type="button" className="btn-ghost" onClick={removeCover} disabled={coverBusy}>
                Remove
              </button>
            ) : null}
          </div>
        </div>

        <div className="event-admin-info">
          <div className="event-admin-tags">
            <span className="event-type-tag">{eventTypeLabel(event.event_type)}</span>
            <span className={`status-pill ${date?.isPast ? "" : "ok"}`}>{date?.isPast ? "Ended" : "Upcoming"}</span>
            {/* Matches the public page: past events never take RSVPs, whatever the toggle says. */}
            <span className="status-pill">{date?.isPast || !event.rsvp_enabled ? "RSVP closed" : "RSVP open"}</span>
          </div>
          {date?.isPast ? (
            <p className="status-note is-warning event-admin-ended-note">
              The date has passed, so the public page shows this event as ended and doesn&apos;t take RSVPs. Change the date in Edit details to
              reopen it.
            </p>
          ) : null}
          <h1>{event.title}</h1>
          <ul className="event-admin-facts">
            <li>
              <span className="material-symbols-outlined" aria-hidden="true">
                calendar_today
              </span>
              {date ? `${date.longDate}${date.time ? ` · ${date.time}` : ""}` : event.starts_at}
            </li>
            <li>
              <span className="material-symbols-outlined" aria-hidden="true">
                location_on
              </span>
              <span>
                {event.venue || "Venue to be announced"}
                {event.location_url ? (
                  <>
                    {" · "}
                    <a href={event.location_url} target="_blank" rel="noopener noreferrer nofollow" className="event-admin-map">
                      Map link
                    </a>
                  </>
                ) : (
                  <span className="event-admin-nomap"> · No map link</span>
                )}
              </span>
            </li>
          </ul>
          <p className="event-admin-description">{event.description || "No description yet."}</p>
          <div className="event-admin-actions">
            <button type="button" className="btn-secondary" onClick={() => setEditing(true)}>
              <span className="material-symbols-outlined" aria-hidden="true">
                edit
              </span>
              Edit details
            </button>
            <a href={publicPath} target="_blank" rel="noreferrer" className="btn-primary">
              <span className="material-symbols-outlined" aria-hidden="true">
                open_in_new
              </span>
              View public page
            </a>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                navigator.clipboard.writeText(`${appOrigin()}${publicPath}`).then(() => {
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1800);
                });
              }}
            >
              <span className="material-symbols-outlined" aria-hidden="true">
                {copied ? "check" : "link"}
              </span>
              {copied ? "Copied" : "Copy link"}
            </button>
          </div>
        </div>
      </header>

      {error ? <p className="form-error">{error}</p> : null}

      <section className="event-admin-stats">
        <div>
          <span>RSVPs</span>
          <strong>{event.rsvp_count}</strong>
          {capacity ? (
            <>
              <small>
                of {capacity} spots · {fill}% full
              </small>
              <span className="event-meter" aria-hidden="true">
                <span style={{ width: `${fill}%` }} />
              </span>
            </>
          ) : (
            <small>No capacity limit</small>
          )}
        </div>
        <div>
          <span>Checked in</span>
          <strong>{checkedIn}</strong>
          <small>{attendees.length ? `${checkInRate}% of RSVPs` : "Nobody yet"}</small>
          <span className="event-meter is-success" aria-hidden="true">
            <span style={{ width: `${checkInRate}%` }} />
          </span>
        </div>
        <div>
          <span>{date?.isPast ? "Didn't check in" : "Still to arrive"}</span>
          <strong>{Math.max(0, attendees.length - checkedIn)}</strong>
          <small>{date?.isPast ? "Event has ended" : date ? `Starts ${date.shortDate}${date.time ? `, ${date.time}` : ""}` : ""}</small>
        </div>
      </section>

      <article className="panel-card event-guest-card">
        <div className="event-guest-head">
          <div>
            <h2>Guest list</h2>
            <p className="muted-copy">
              {event.can_view_attendees === false
                ? "Your role can't see who is coming."
                : `${attendees.length} ${attendees.length === 1 ? "person has" : "people have"} RSVP'd. Check people in at the door.`}
            </p>
          </div>
          {attendees.length > 0 ? (
            <div className="event-guest-tools">
              <label className="event-guest-search">
                <span className="material-symbols-outlined" aria-hidden="true">
                  search
                </span>
                <input value={query} onChange={(input) => setQuery(input.target.value)} placeholder="Search name or email" aria-label="Search guests" />
              </label>
              <div className="segmented" role="tablist" aria-label="Filter guests">
                {(
                  [
                    ["all", `All ${attendees.length}`],
                    ["waiting", `Not in ${attendees.length - checkedIn}`],
                    ["in", `Checked in ${checkedIn}`],
                  ] as [Filter, string][]
                ).map(([key, label]) => (
                  <button key={key} type="button" role="tab" aria-selected={filter === key} className={filter === key ? "is-active" : ""} onClick={() => setFilter(key)}>
                    {label}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        {event.can_view_attendees === false ? null : attendees.length === 0 ? (
          <div className="empty-block">
            <span className="material-symbols-outlined" aria-hidden="true">
              confirmation_number
            </span>
            <h3>No RSVPs yet</h3>
            <p>Share the public page. Everyone who RSVPs shows up here for check-in.</p>
          </div>
        ) : visible.length === 0 ? (
          <p className="muted-copy event-guest-empty">No guests match that search.</p>
        ) : (
          <ul className="event-guest-list">
            {visible.map((attendee) => (
              <li key={attendee.id} className={attendee.checked_in_at ? "is-in" : ""}>
                <span className="event-guest-avatar" aria-hidden="true">
                  {initials(attendee.full_name)}
                </span>
                <div className="event-guest-name">
                  <strong>{attendee.full_name}</strong>
                  <span>{attendee.email}</span>
                </div>
                <span className="event-guest-kind">{attendee.member_id ? "Member" : "Guest"}</span>
                <span className="event-guest-when">RSVP {timeOf(attendee.rsvp_at)}</span>
                {attendee.checked_in_at ? (
                  <span className="event-guest-in">
                    <span className="material-symbols-outlined" aria-hidden="true">
                      check_circle
                    </span>
                    In at {timeOf(attendee.checked_in_at).split(", ").pop()}
                  </span>
                ) : (
                  <button type="button" className="btn-secondary" onClick={() => checkIn(attendee.id)} disabled={workingId === attendee.id}>
                    {workingId === attendee.id ? "Checking in…" : "Check in"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </article>
      {editing ? (
        <EditEventModal
          workspaceId={workspace.id}
          event={event}
          onClose={() => setEditing(false)}
          onSaved={(updated) => {
            setEvent((current) => (current ? { ...current, ...updated } : current));
            setEditing(false);
            refreshPublicEvent(workspace.id, event.id);
          }}
        />
      ) : null}
    </section>
  );
}
