"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useRef, useState } from "react";

import GoogleButton from "@/components/google-button";
import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api";
import { splitEventStart } from "@/lib/event-format";
import { durationLabel, MEETING_FLASH, MEETING_TYPES, meetingTypeLabel, type MeetingDetail, type MeetingTools } from "@/lib/meeting";

import PeoplePicker, { type Person } from "./people-picker";

type Workspace = { id: number; slug: string; name: string };
type LinkChoice = "meet" | "own" | "none";
type InviteChoice = "nobody" | "everyone" | "chosen";
type Draft = {
  title: string;
  type: string;
  date: string;
  time: string;
  duration: number;
  venue: string;
  agenda: string;
  link: LinkChoice;
  url: string;
  invite: InviteChoice;
  people: Person[];
  guests: string;
  calendar: boolean;
  account: "mine" | "workspace";
  notetaker: boolean;
};

const DURATIONS = [30, 45, 60, 90, 120, 180];

function startingDraft(tools: MeetingTools, meeting?: MeetingDetail): Draft {
  const ready = tools.my_google_calendar || tools.google_calendar;
  const start = splitEventStart(meeting?.scheduled_for);
  return {
    title: meeting?.title || "",
    type: meeting?.meeting_type || "general",
    date: start.date,
    time: start.time,
    duration: meeting?.duration_minutes || 60,
    venue: meeting?.venue || "",
    agenda: (meeting?.agenda || []).join("\n"),
    link: meeting ? (meeting.virtual_link_provider === "google_meet" ? "meet" : meeting.virtual_link ? "own" : "none") : ready ? "meet" : "none",
    url: meeting?.virtual_link_provider === "google_meet" ? "" : meeting?.virtual_link || "",
    invite: meeting?.invite_members ? "everyone" : meeting?.invitees.length ? "chosen" : "nobody",
    people: (meeting?.invitees || []).map((person) => ({ id: person.member_id, name: person.name })),
    guests: (meeting?.guest_emails || []).join(", "),
    calendar: ready,
    account: tools.my_google_calendar ? "mine" : "workspace",
    notetaker: false,
  };
}

function Choice({
  name,
  checked,
  onChange,
  title,
  text,
  disabled,
}: {
  name: string;
  checked: boolean;
  onChange: () => void;
  title: string;
  text?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className={`check-row ${disabled ? "is-disabled" : ""}`}>
      <input type="radio" name={name} checked={checked} onChange={onChange} disabled={disabled} />
      <span>
        <strong>{title}</strong>
        {text ? <small>{text}</small> : null}
      </span>
    </label>
  );
}

function Select({ value, onChange, children }: { value: string | number; onChange: (value: string) => void; children: ReactNode }) {
  return (
    <span className="select-shell">
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {children}
      </select>
      <span className="material-symbols-outlined" aria-hidden="true">
        expand_more
      </span>
    </span>
  );
}

/** Schedule a meeting, or change one: when, how to join, and who's invited. */
export default function MeetingForm({
  workspace,
  initialTools,
  meeting,
}: {
  workspace: Workspace;
  initialTools: MeetingTools;
  meeting?: MeetingDetail;
}) {
  const router = useRouter();
  const [tools, setTools] = useState(initialTools);
  const [draft, setDraft] = useState(() => startingDraft(initialTools, meeting));
  const [saving, setSaving] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const finishing = useRef(false); // Google's code works once, and effects run twice in development

  const base = `/${workspace.slug}/meetings`;
  const back = meeting ? `${base}/${meeting.id}` : base;
  const draftKey = `quorum-meeting-draft:${workspace.slug}:${meeting?.id || "new"}`;
  const set = (changes: Partial<Draft>) => setDraft((current) => ({ ...current, ...changes }));

  // Coming back from Google: bring back what was typed, then finish connecting as the signed-in person.
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const code = query.get("google_code");
    const state = query.get("google_state");
    const refused = query.get("status") === "error";
    if (finishing.current || (!(code && state) && !refused)) return;
    finishing.current = true;
    window.history.replaceState(null, "", window.location.pathname);
    try {
      const saved = window.sessionStorage.getItem(draftKey);
      if (saved) setDraft(JSON.parse(saved) as Draft);
      window.sessionStorage.removeItem(draftKey);
    } catch {
      // Nothing saved: carry on with the form as it is.
    }
    if (refused) {
      setError("Google wasn't connected. You can try again, or schedule without it.");
      return;
    }
    async function finish() {
      setConnecting(true);
      try {
        const result = await apiPost<{ message: string }, { code: string; state: string }>(
          `/workspaces/${workspace.id}/integrations/google/mine/complete`,
          { code: code!, state: state! },
        );
        setTools(await apiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`));
        setDraft((current) => ({ ...current, account: "mine", calendar: true, link: current.link === "none" ? "meet" : current.link }));
        setNotice(result.message);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to connect Google.");
      } finally {
        setConnecting(false);
      }
    }
    finish();
  }, [draftKey, workspace.id]);

  const googleReady = tools.my_google_calendar || tools.google_calendar;
  const onGoogle = Boolean(meeting?.on_google);
  const usesGoogle = onGoogle || (googleReady && (draft.link === "meet" || draft.calendar));
  const account = draft.account === "mine" && tools.my_google_calendar ? "mine" : tools.google_calendar ? "workspace" : "mine";
  const accountEmail = account === "mine" ? tools.my_google_email : tools.google_email;
  const guests = draft.guests.split(/[\s,;]+/).filter(Boolean);

  async function connectGoogle() {
    setConnecting(true);
    setError(null);
    try {
      const result = await apiPost<{ authorization_url: string }, { meeting_id?: number }>(
        `/workspaces/${workspace.id}/integrations/google/mine/start`,
        { meeting_id: meeting?.id },
      );
      window.sessionStorage.setItem(draftKey, JSON.stringify(draft));
      window.location.href = result.authorization_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to open Google.");
      setConnecting(false);
    }
  }

  async function disconnectGoogle() {
    if (!window.confirm("Disconnect your Google account? Meetings already on your calendar stay there, but Quorum can't update them, and your messages stop coming from you.")) return;
    setConnecting(true);
    try {
      await apiDelete(`/workspaces/${workspace.id}/integrations/google/mine`);
      const next = await apiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`);
      setTools(next);
      if (!next.google_calendar && draft.link === "meet" && !onGoogle) set({ link: "none" });
      setNotice("Your Google account is disconnected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to disconnect Google.");
    } finally {
      setConnecting(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draft.invite === "chosen" && !draft.people.length && !(usesGoogle && guests.length)) {
      setError("Choose at least one person to invite, or pick “Nobody yet”.");
      return;
    }
    setSaving(true);
    setError(null);
    const values = {
      title: draft.title.trim(),
      meeting_type: draft.type,
      scheduled_for: `${draft.date} ${draft.time}`,
      duration_minutes: draft.duration,
      time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Africa/Lagos",
      venue: draft.venue.trim() || null,
      agenda: draft.agenda
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean),
      virtual_link: draft.link === "own" ? draft.url.trim() : null,
      create_meet_link: draft.link === "meet",
      invite_members: draft.invite === "everyone",
      invitee_member_ids: draft.invite === "chosen" ? draft.people.map((person) => person.id) : [],
      guest_emails: usesGoogle && draft.invite !== "nobody" ? guests : [],
      schedule_on_google: usesGoogle && !onGoogle,
      google_account: account,
      add_fireflies_notetaker: usesGoogle && !onGoogle && tools.fireflies_connected && draft.notetaker,
    };
    try {
      const path = `/workspaces/${workspace.id}/meetings`;
      const saved = meeting
        ? await apiPatch<MeetingDetail, typeof values>(`${path}/${meeting.id}`, values)
        : await apiPost<MeetingDetail, typeof values>(path, values);
      const done = saved.scheduling_warning
        ? { warning: saved.scheduling_warning }
        : { notice: meeting ? "Changes saved." : usesGoogle ? "Scheduled and added to Google Calendar." : "Meeting scheduled." };
      window.sessionStorage.setItem(MEETING_FLASH, JSON.stringify(done));
      router.push(`${base}/${saved.id}`);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save the meeting.");
      setSaving(false);
    }
  }

  const chosenCount = draft.invite === "chosen" ? draft.people.length : 0;
  const total = chosenCount + (usesGoogle ? guests.length : 0);
  const whom = draft.invite === "everyone" ? "every member" : `${total} ${total === 1 ? "person" : "people"}`;
  const outcome =
    draft.invite === "nobody"
      ? usesGoogle && !onGoogle
        ? `This goes on ${accountEmail ? `the calendar for ${accountEmail}` : "your Google calendar"}. Nobody is emailed.`
        : "Nobody is emailed."
      : usesGoogle
        ? onGoogle
          ? `If you change anything, Google emails ${whom}.`
          : `Google emails a calendar invite to ${whom} from ${accountEmail || "your account"}.`
        : tools.is_demo
          ? "In your own workspace, Quorum emails an invite to each person. The demo doesn't send emails."
          : tools.email_invites
            ? `${tools.email_from ? `An email goes to ${whom} from ${tools.email_from}` : `Quorum emails ${whom}`}, with a file that adds it to their calendar.`
            : "Nobody will be emailed until you connect your Google account above.";

  return (
    <form className="schedule-meeting-form" onSubmit={submit}>
      {notice ? <p className="status-note">{notice}</p> : null}

      <article className="panel-card form-stack">
        <label>
          Title
          <input
            value={draft.title}
            onChange={(event) => set({ title: event.target.value })}
            placeholder="e.g. Exco planning meeting"
            minLength={2}
            maxLength={180}
            required
          />
        </label>
        <div className="form-three">
          <label>
            Date
            <input type="date" value={draft.date} onChange={(event) => set({ date: event.target.value })} required />
          </label>
          <label>
            Starts
            <input type="time" value={draft.time} onChange={(event) => set({ time: event.target.value })} required />
          </label>
          <label>
            Lasts
            <Select value={draft.duration} onChange={(value) => set({ duration: Number(value) })}>
              {[...new Set([...DURATIONS, draft.duration])]
                .sort((a, b) => a - b)
                .map((minutes) => (
                  <option key={minutes} value={minutes}>
                    {durationLabel(minutes)}
                  </option>
                ))}
            </Select>
          </label>
        </div>
        <div className="form-two">
          <label>
            Kind of meeting
            <Select value={draft.type} onChange={(value) => set({ type: value })}>
              {[...new Set([...Object.keys(MEETING_TYPES), draft.type])].map((type) => (
                <option key={type} value={type}>
                  {meetingTypeLabel(type)}
                </option>
              ))}
            </Select>
          </label>
          <label>
            <span>
              Venue <span className="label-optional">(optional)</span>
            </span>
            <input value={draft.venue} onChange={(event) => set({ venue: event.target.value })} placeholder="e.g. Faculty board room" maxLength={200} />
          </label>
        </div>
        <label>
          <span>
            Agenda <span className="label-optional">(optional)</span>
          </span>
          <textarea rows={4} value={draft.agenda} onChange={(event) => set({ agenda: event.target.value })} placeholder="One item per line" />
        </label>
      </article>

      <fieldset className="panel-card meeting-choice">
        <legend>Online link</legend>
        <Choice
          name="link"
          checked={draft.link === "meet"}
          onChange={() => set({ link: "meet" })}
          disabled={!googleReady && !onGoogle}
          title="Create a Google Meet link"
          text={
            googleReady || onGoogle
              ? "Quorum makes the link and puts the meeting on Google Calendar."
              : tools.is_demo
                ? "Connecting Google is switched off in the demo. In your own workspace you can use your own account."
                : tools.can_connect_google
                  ? "Connect Google below to use this."
                  : "Google isn't available yet."
          }
        />
        <Choice
          name="link"
          checked={draft.link === "own"}
          onChange={() => set({ link: "own" })}
          title="Add a link I already have"
          text="Zoom, Microsoft Teams, Google Meet or anything else."
        />
        {draft.link === "own" ? (
          <label className="meeting-choice-more">
            Meeting link
            <input
              type="url"
              value={draft.url}
              onChange={(event) => set({ url: event.target.value })}
              placeholder="https://zoom.us/j/…"
              maxLength={2000}
              required
            />
          </label>
        ) : null}
        <Choice name="link" checked={draft.link === "none"} onChange={() => set({ link: "none" })} title="No link" text="Everyone meets in person." />

        {!onGoogle ? (
          <div className="meeting-google">
            {googleReady && draft.link !== "meet" ? (
              <label className="check-row">
                <input type="checkbox" checked={draft.calendar} onChange={(event) => set({ calendar: event.target.checked })} />
                <span>
                  <strong>Also put it on Google Calendar</strong>
                </span>
              </label>
            ) : null}
            {tools.my_google_calendar && tools.google_calendar && usesGoogle ? (
              <label className="meeting-google-account">
                Schedule from
                <Select value={account} onChange={(value) => set({ account: value as Draft["account"] })}>
                  <option value="mine">{tools.my_google_email || "My account"} (mine)</option>
                  <option value="workspace">{tools.google_email || "Shared account"} (shared)</option>
                </Select>
              </label>
            ) : null}
            {tools.my_google_calendar ? (
              <p className="meeting-google-line">
                Your Google account is connected{tools.my_google_email ? ` as ${tools.my_google_email}` : ""}.{" "}
                {!tools.my_google_gmail ? (
                  <>
                    It can&apos;t send email for you yet.{" "}
                    <button type="button" className="text-link-button" onClick={connectGoogle} disabled={connecting}>
                      Connect again
                    </button>{" "}
                    to allow that.{" "}
                  </>
                ) : null}
                <button type="button" className="text-link-button" onClick={disconnectGoogle} disabled={connecting}>
                  Disconnect
                </button>
              </p>
            ) : tools.can_connect_google ? (
              <div className="meeting-google-connect">
                <p>
                  {tools.google_calendar
                    ? `Meetings are scheduled from ${tools.google_email || "the shared account"}. Connect your Google account and they come from you instead.`
                    : "Connect your Google account to create Meet links, and so invites come from you."}
                </p>
                <GoogleButton label={connecting ? "Connecting…" : "Connect my Google"} onClick={connectGoogle} disabled={connecting} />
              </div>
            ) : null}
            {tools.fireflies_connected && usesGoogle ? (
              <label className="check-row">
                <input type="checkbox" checked={draft.notetaker} onChange={(event) => set({ notetaker: event.target.checked })} />
                <span>
                  <strong>Add the Fireflies notetaker</strong>
                  <small>It joins and records, so you can bring in the transcript afterwards. Let people know they&apos;re being recorded.</small>
                </span>
              </label>
            ) : null}
          </div>
        ) : null}
      </fieldset>

      <fieldset className="panel-card meeting-choice">
        <legend>Who&apos;s invited</legend>
        <Choice name="invite" checked={draft.invite === "nobody"} onChange={() => set({ invite: "nobody" })} title="Nobody yet" />
        <Choice name="invite" checked={draft.invite === "everyone"} onChange={() => set({ invite: "everyone" })} title="Every member" />
        <Choice name="invite" checked={draft.invite === "chosen"} onChange={() => set({ invite: "chosen" })} title="Choose people" />
        {draft.invite === "chosen" ? (
          <div className="meeting-choice-more">
            <PeoplePicker workspaceId={workspace.id} chosen={draft.people} onChange={(people) => set({ people })} />
          </div>
        ) : null}
        {draft.invite !== "nobody" && usesGoogle ? (
          <label className="meeting-choice-more">
            <span>
              Guests from outside <span className="label-optional">(optional)</span>
            </span>
            <input
              value={draft.guests}
              onChange={(event) => set({ guests: event.target.value })}
              placeholder="dean@university.edu, sponsor@company.com"
            />
          </label>
        ) : null}
        <p className="meeting-outcome">
          <span className="material-symbols-outlined" aria-hidden="true">
            {draft.invite === "nobody" ? "notifications_off" : "mail"}
          </span>
          {outcome}
        </p>
      </fieldset>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="form-actions">
        <Link href={back} className="btn-ghost">
          Cancel
        </Link>
        <button className="btn-primary" disabled={saving || connecting} type="submit">
          {saving ? "Saving…" : meeting ? "Save changes" : "Schedule meeting"}
        </button>
      </div>
    </form>
  );
}
