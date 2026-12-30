"use client";

import { FormEvent, useState } from "react";

import PeoplePicker, { type Person } from "@/components/meetings/people-picker";
import { apiPut } from "@/lib/api";
import { initials } from "@/lib/labels";
import type { MeetingDetail } from "@/lib/meeting";

const SOURCES: Record<string, string> = {
  google_meet: "From the Google Meet call.",
  fireflies: "From the Fireflies recording.",
};

/** Who was there: worked out from the call where possible, and corrected by hand. */
export default function AttendanceCard({
  meeting,
  workspaceId,
  path,
  onChange,
}: {
  meeting: MeetingDetail;
  workspaceId: number;
  path: string;
  onChange: (meeting: MeetingDetail) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [people, setPeople] = useState<Person[]>([]);
  const [others, setOthers] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const present = meeting.present;
  const unchecked = meeting.attendance_source === "transcript";
  const here = new Set((present || []).map((person) => person.member_id));
  const missing = present && !unchecked ? meeting.invitees.filter((person) => !here.has(person.member_id)) : [];

  function edit() {
    setPeople((present || []).map((person) => ({ id: person.member_id, name: person.name })));
    setOthers(meeting.present_others.join(", "));
    setError(null);
    setEditing(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await apiPut<MeetingDetail, { member_ids: number[]; others: string[] }>(`${path}/attendance`, {
        member_ids: people.map((person) => person.id),
        others: others
          .split(/[,\n]/)
          .map((name) => name.trim())
          .filter(Boolean),
      });
      onChange(updated);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save who was there.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="panel-card attendance-card">
      <div className="card-head compact">
        <h2>Who was there</h2>
        {meeting.can_manage && !editing && present ? (
          <button type="button" className="btn-ghost" onClick={edit}>
            {unchecked ? "Check" : "Change"}
          </button>
        ) : null}
      </div>
      {editing ? (
        <form className="form-stack" onSubmit={save}>
          {meeting.invitees.length && meeting.invitees.some((person) => !people.some((one) => one.id === person.member_id)) ? (
            <button
              type="button"
              className="text-link-button"
              onClick={() =>
                setPeople((now) => [
                  ...now,
                  ...meeting.invitees.filter((person) => !now.some((one) => one.id === person.member_id)).map((person) => ({ id: person.member_id, name: person.name })),
                ])
              }
            >
              Add everyone who was invited
            </button>
          ) : null}
          <PeoplePicker workspaceId={workspaceId} chosen={people} onChange={setPeople} label="People who were there" />
          <label>
            <span>
              Anyone else <span className="label-optional">(optional)</span>
            </span>
            <input value={others} onChange={(event) => setOthers(event.target.value)} placeholder="Dean Musa, Mrs Bello" />
          </label>
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <div className="form-actions">
            <button type="button" className="btn-ghost" onClick={() => setEditing(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={busy || (!people.length && !others.trim())}>
              {busy ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      ) : !present ? (
        <>
          <p className="muted-copy">Tick who came, and the count goes into the minutes. Bringing in the transcript fills this in where it can.</p>
          <button type="button" className="btn-secondary" onClick={edit}>
            Record attendance
          </button>
        </>
      ) : (
        <>
          {unchecked ? (
            <p className="status-note is-info">These people speak in the transcript. Add anyone who was there but quiet, then save.</p>
          ) : (
            <p className="attendance-count">{meeting.attendance_line}</p>
          )}
          <ul className="people-list">
            {present.map((person) => (
              <li key={person.member_id}>
                <span className="people-avatar" aria-hidden="true">
                  {initials(person.name)}
                </span>
                {person.name}
              </li>
            ))}
            {meeting.present_others.map((name) => (
              <li key={name}>
                <span className="people-avatar is-guest" aria-hidden="true">
                  {initials(name)}
                </span>
                <span>
                  {name} <small>not a member</small>
                </span>
              </li>
            ))}
          </ul>
          {missing.length ? <p className="muted-copy">Invited but not there: {missing.map((person) => person.name).join(", ")}.</p> : null}
          {SOURCES[meeting.attendance_source || ""] ? <p className="muted-copy">{SOURCES[meeting.attendance_source || ""]}</p> : null}
        </>
      )}
    </article>
  );
}
