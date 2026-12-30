"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import BackLink from "@/components/back-link";
import { apiGet, apiPost } from "@/lib/api";
import { initials } from "@/lib/labels";
import {
  linkName,
  MEETING_FLASH,
  meetingStatus,
  meetingTypeLabel,
  meetingWhen,
  type MeetingDetail,
  type MeetingTools,
} from "@/lib/meeting";

import ActionItems from "./action-items";
import AttendanceCard from "./attendance-card";
import MinutesCard from "./minutes-card";
import TranscriptCard from "./transcript-card";

type Workspace = { id: number; slug: string; name: string };

export default function MeetingClient({
  workspace,
  initialMeeting,
  tools,
}: {
  workspace: Workspace;
  initialMeeting: MeetingDetail;
  tools: MeetingTools;
}) {
  const [meeting, setMeeting] = useState(initialMeeting);
  const [flash, setFlash] = useState<{ notice?: string; warning?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [copied, setCopied] = useState(false);
  const [transcriptOpen, setTranscriptOpen] = useState(false);

  const base = `/${workspace.slug}/meetings`;
  const path = `/workspaces/${workspace.id}/meetings/${meeting.id}`;
  const when = meetingWhen(meeting);
  const status = meetingStatus(meeting);
  const cancelled = meeting.status === "cancelled";
  const over = !when || when.phase === "over";
  const invited = meeting.invite_members || meeting.invitees.length > 0 || meeting.guest_count > 0;

  useEffect(() => setMeeting(initialMeeting), [initialMeeting]);

  useEffect(() => {
    const saved = window.sessionStorage.getItem(MEETING_FLASH);
    if (!saved) return;
    window.sessionStorage.removeItem(MEETING_FLASH);
    try {
      setFlash(JSON.parse(saved));
    } catch {
      // Not ours; nothing to show.
    }
  }, []);

  // AI drafting runs on the server; check back until it's done.
  const drafting = meeting.minutes_state === "drafting";
  useEffect(() => {
    if (!drafting) return;
    const timer = window.setInterval(async () => {
      try {
        const latest = await apiGet<MeetingDetail>(path);
        if (latest.minutes_state !== "drafting") setMeeting(latest);
      } catch {
        // Try again on the next tick.
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [drafting, path]);

  async function cancelMeeting() {
    const question = invited ? "Cancel this meeting? The people invited will be told." : "Cancel this meeting?";
    if (!window.confirm(question)) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await apiPost<MeetingDetail, Record<string, never>>(`${path}/cancel`, {});
      setMeeting(updated);
      setFlash(updated.scheduling_warning ? { warning: updated.scheduling_warning } : { notice: "Meeting cancelled." });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to cancel the meeting.");
    } finally {
      setCancelling(false);
    }
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(meeting.virtual_link || "");
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Your browser wouldn't copy the link. Open it and copy it from the address bar.");
    }
  }

  const agenda = (
    <article className="panel-card">
      <h2>Agenda</h2>
      {meeting.agenda.length ? (
        <ol className="agenda-list">
          {meeting.agenda.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ol>
      ) : (
        <p className="muted-copy">No agenda yet.</p>
      )}
    </article>
  );
  const showMinutes = !cancelled && (over || meeting.minutes_state !== "none");
  // Nothing has been said yet at a meeting that hasn't started.
  const started = !when || when.phase !== "ahead";
  const showTranscript = meeting.can_manage && !cancelled && (started || Boolean(meeting.transcript));
  const showAttendance = !cancelled && (Boolean(meeting.present) || (meeting.can_manage && started));
  // The attendance card then says who came and who didn't.
  const counted = over && Boolean(meeting.attendance_line);
  const told = tools.email_invites ? `in Quorum and by email from ${tools.email_from || "Quorum"}` : "in Quorum";

  function askForTranscript() {
    setTranscriptOpen(true);
    window.setTimeout(() => {
      const card = document.getElementById("transcript");
      card?.scrollIntoView({ behavior: "smooth", block: "start" });
      card?.querySelector<HTMLButtonElement>(".transcript-sources button")?.focus({ preventScroll: true });
    }, 50);
  }

  return (
    <section className="page-stack meeting-page">
      <BackLink href={base} label="All meetings" />
      <header className="page-head row">
        <div>
          <h1>{meeting.title}</h1>
          <p className="meeting-head-line">
            <span className={`status-pill plain ${status.tone}`}>{status.label}</span>
            {meetingTypeLabel(meeting.meeting_type)}
          </p>
        </div>
        {!cancelled ? (
          <div className="page-actions">
            {meeting.can_manage && !over ? (
              <button type="button" className="btn-ghost" onClick={cancelMeeting} disabled={cancelling}>
                {cancelling ? "Cancelling…" : "Cancel meeting"}
              </button>
            ) : null}
            {meeting.can_manage ? (
              <Link href={`${base}/${meeting.id}/edit`} className="btn-secondary">
                Edit
              </Link>
            ) : null}
            {meeting.virtual_link && !over ? (
              <a href={meeting.virtual_link} target="_blank" rel="noreferrer" className="btn-primary">
                <span className="material-symbols-outlined" aria-hidden="true">
                  videocam
                </span>
                Join
              </a>
            ) : null}
          </div>
        ) : null}
      </header>

      {flash.notice ? <p className="status-note">{flash.notice}</p> : null}
      {flash.warning ? <p className="status-note is-warning">{flash.warning}</p> : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      <section className="content-grid">
        <div className="side-stack">
          {showMinutes ? (
            <MinutesCard
              meeting={meeting}
              path={path}
              aiReady={tools.ai_ready}
              onChange={(minutes, state) => setMeeting((current) => ({ ...current, minutes, minutes_state: state }))}
              onDrafting={setMeeting}
              onNeedTranscript={askForTranscript}
            />
          ) : (
            agenda
          )}
          {meeting.action_items.length || (meeting.can_manage && showMinutes) ? (
            <ActionItems
              meeting={meeting}
              workspaceId={workspace.id}
              path={path}
              emailsFrom={told}
              onChange={(items) => setMeeting((current) => ({ ...current, action_items: items }))}
            />
          ) : null}
          {showTranscript ? (
            <TranscriptCard
              meeting={meeting}
              tools={tools}
              workspaceId={workspace.id}
              path={path}
              open={transcriptOpen}
              onToggle={setTranscriptOpen}
              onChange={(updated) => {
                setMeeting(updated);
                setTranscriptOpen(false);
              }}
            />
          ) : null}
        </div>

        <div className="side-stack">
          <article className="panel-card">
            <h2>Details</h2>
            <ul className="meeting-facts">
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">
                  schedule
                </span>
                <div>
                  <strong>{when?.longDate || meeting.scheduled_for}</strong>
                  {when ? <p>{when.hours}</p> : null}
                </div>
              </li>
              {meeting.venue ? (
                <li>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    location_on
                  </span>
                  <div>
                    <strong>{meeting.venue}</strong>
                  </div>
                </li>
              ) : null}
              {meeting.virtual_link ? (
                <li>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    videocam
                  </span>
                  <div>
                    <strong>{linkName(meeting.virtual_link)}</strong>
                    <p className="meeting-link-text">{meeting.virtual_link.replace(/^https?:\/\//, "")}</p>
                    <button type="button" className="text-link-button" onClick={copyLink}>
                      {copied ? "Copied" : "Copy link"}
                    </button>
                  </div>
                </li>
              ) : null}
              {meeting.calendar_event_link && meeting.on_google ? (
                <li>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    calendar_month
                  </span>
                  <div>
                    <strong>On Google Calendar</strong>
                    <a href={meeting.calendar_event_link} target="_blank" rel="noreferrer">
                      Open the event
                    </a>
                  </div>
                </li>
              ) : null}
            </ul>
          </article>

          {showAttendance ? <AttendanceCard meeting={meeting} workspaceId={workspace.id} path={path} onChange={setMeeting} /> : null}

          {!counted ? (
            <article className="panel-card">
              <h2>Invited</h2>
              {meeting.invite_members ? <p className="muted-copy">Every member{meeting.guest_count ? ", and:" : "."}</p> : null}
              {!invited ? (
                <p className="muted-copy">
                  Nobody yet.{" "}
                  {meeting.can_manage && !cancelled && !over ? <Link href={`${base}/${meeting.id}/edit`}>Invite people</Link> : null}
                </p>
              ) : (
                <ul className="people-list">
                  {meeting.invitees.map((person) => (
                    <li key={person.member_id}>
                      <span className="people-avatar" aria-hidden="true">
                        {initials(person.name)}
                      </span>
                      {person.name}
                    </li>
                  ))}
                  {meeting.guest_emails.map((address) => (
                    <li key={address}>
                      <span className="people-avatar" aria-hidden="true">
                        @
                      </span>
                      {address}
                    </li>
                  ))}
                  {meeting.guest_count > meeting.guest_emails.length ? (
                    <li>
                      {meeting.guest_count} {meeting.guest_count === 1 ? "guest" : "guests"} from outside
                    </li>
                  ) : null}
                </ul>
              )}
            </article>
          ) : null}
          {showMinutes ? agenda : null}
        </div>
      </section>
    </section>
  );
}
