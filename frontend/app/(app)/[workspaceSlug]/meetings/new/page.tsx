"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState, use } from "react";
import { useRouter } from "next/navigation";

import BackLink from "@/components/back-link";
import { GoogleMark } from "@/components/google-button";
import { apiGet, apiPost } from "@/lib/api";

type Workspace = { id: number; slug: string; name: string };
type IntegrationStatus = { google_connected: boolean; google_calendar: boolean; google_email?: string | null; fireflies_connected: boolean };
type CreatedMeeting = { id: number; scheduling_warning?: string | null };
type MeetingPayload = {
  title: string;
  scheduled_for: string;
  agenda: string[];
  meeting_type: string;
  venue?: string;
  duration_minutes: number;
  time_zone: string;
  schedule_on_google: boolean;
  invite_members: boolean;
  add_fireflies_notetaker: boolean;
};

const DURATIONS = [30, 45, 60, 90, 120];

export default function NewMeetingPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const router = useRouter();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [title, setTitle] = useState("");
  const [scheduledFor, setScheduledFor] = useState("");
  const [duration, setDuration] = useState(60);
  const [venue, setVenue] = useState("");
  const [agenda, setAgenda] = useState("");
  const [onGoogle, setOnGoogle] = useState(true);
  const [inviteMembers, setInviteMembers] = useState(true);
  const [addNotetaker, setAddNotetaker] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        setStatus(await apiGet<IntegrationStatus>(`/workspaces/${found.id}/integrations/status`).catch(() => null));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load workspace.");
      }
    }
    load();
  }, [params.workspaceSlug]);

  const calendarReady = Boolean(status?.google_calendar);
  const scheduleOnGoogle = calendarReady && onGoogle;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace) return;
    setLoading(true);
    setError(null);
    try {
      const meeting = await apiPost<CreatedMeeting, MeetingPayload>(`/workspaces/${workspace.id}/meetings`, {
        title: title.trim(),
        scheduled_for: scheduledFor.replace("T", " "),
        agenda: agenda
          .split("\n")
          .map((item) => item.trim())
          .filter(Boolean),
        meeting_type: "general",
        venue: venue.trim() || undefined,
        duration_minutes: duration,
        time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Africa/Lagos",
        schedule_on_google: scheduleOnGoogle,
        invite_members: scheduleOnGoogle && inviteMembers,
        add_fireflies_notetaker: scheduleOnGoogle && Boolean(status?.fireflies_connected) && addNotetaker,
      });
      const query = meeting.scheduling_warning
        ? `?warning=${encodeURIComponent(meeting.scheduling_warning)}`
        : scheduleOnGoogle
          ? `?notice=${encodeURIComponent(`Added to Google Calendar${inviteMembers ? " and invites sent to members" : ""}.`)}`
          : "";
      router.push(`/${params.workspaceSlug}/meetings/${meeting.id}${query}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create meeting.");
      setLoading(false);
    }
  }

  return (
    <section className="page-stack schedule-meeting-page">
      <BackLink href={`/${params.workspaceSlug}/meetings`} label="All meetings" />
      <header className="page-head">
        <p className="eyebrow">Meetings</p>
        <h1>Schedule a meeting</h1>
        <p>Set the details once. Quorum can put it on Google Calendar, add a Meet link and invite your members.</p>
      </header>

      <form className="schedule-meeting-form" onSubmit={submit}>
        <article className="panel-card form-stack">
          <label>
            Title
            <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Exco planning meeting" required />
          </label>
          <div className="form-two">
            <label>
              Date and time
              <input type="datetime-local" value={scheduledFor} onChange={(event) => setScheduledFor(event.target.value)} required />
            </label>
            <label>
              Duration
              <select value={duration} onChange={(event) => setDuration(Number(event.target.value))}>
                {DURATIONS.map((minutes) => (
                  <option key={minutes} value={minutes}>
                    {minutes < 60 ? `${minutes} minutes` : `${minutes / 60} hour${minutes > 60 ? "s" : ""}`}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            <span>
              Venue <span className="label-optional">(optional)</span>
            </span>
            <input value={venue} onChange={(event) => setVenue(event.target.value)} placeholder="e.g. Faculty board room" />
          </label>
          <label>
            Agenda
            <textarea rows={5} value={agenda} onChange={(event) => setAgenda(event.target.value)} placeholder="One agenda item per line" />
          </label>
        </article>

        <article className="panel-card schedule-online">
          <div className="schedule-online-head">
            <span className="integration-logo integration-logo-google">
              <GoogleMark size={22} />
            </span>
            <div>
              <h2>Google Calendar and Meet</h2>
              <p className="muted-copy">
                {calendarReady
                  ? `Scheduled from ${status?.google_email || "your connected Google account"}.`
                  : status?.google_connected
                    ? "Reconnect Google once to allow calendar scheduling."
                    : "Connect Google to add meetings to your calendar with a Meet link."}
              </p>
            </div>
          </div>

          {calendarReady ? (
            <div className="schedule-options">
              <label className="check-row">
                <input type="checkbox" checked={onGoogle} onChange={(event) => setOnGoogle(event.target.checked)} />
                <span>
                  <strong>Add to Google Calendar with a Meet link</strong>
                  <small>Creates the event and a Google Meet link for this meeting.</small>
                </span>
              </label>
              <label className={`check-row ${onGoogle ? "" : "is-disabled"}`}>
                <input type="checkbox" checked={inviteMembers} disabled={!onGoogle} onChange={(event) => setInviteMembers(event.target.checked)} />
                <span>
                  <strong>Email a calendar invite to all members</strong>
                  <small>Google sends the invite; members can accept from their inbox.</small>
                </span>
              </label>
              {status?.fireflies_connected ? (
                <label className={`check-row ${onGoogle ? "" : "is-disabled"}`}>
                  <input type="checkbox" checked={addNotetaker} disabled={!onGoogle} onChange={(event) => setAddNotetaker(event.target.checked)} />
                  <span>
                    <strong>Add the Fireflies notetaker</strong>
                    <small>Fireflies joins and records, so you can import the transcript afterwards.</small>
                  </span>
                </label>
              ) : null}
            </div>
          ) : (
            <Link href={`/${params.workspaceSlug}/settings/integrations`} className="btn-secondary">
              {status?.google_connected ? "Reconnect Google" : "Set up in Integrations"}
            </Link>
          )}
        </article>

        {error ? <p className="form-error">{error}</p> : null}
        <div className="form-actions">
          <Link href={`/${params.workspaceSlug}/meetings`} className="btn-ghost">
            Cancel
          </Link>
          <button className="btn-primary" disabled={loading || !workspace} type="submit">
            {loading ? (scheduleOnGoogle ? "Scheduling…" : "Creating…") : scheduleOnGoogle ? "Schedule meeting" : "Create meeting"}
          </button>
        </div>
      </form>
    </section>
  );
}
