"use client";

import { FormEvent, useState } from "react";

import MinutesText from "@/components/meetings/minutes-text";
import { aiErrorText } from "@/lib/ai-error";
import { apiPatch, apiPost } from "@/lib/api";
import type { MeetingDetail, Minutes } from "@/lib/meeting";

/** The record of the meeting: read it, correct it, publish it. */
export default function MinutesCard({
  meeting,
  path,
  onChange,
}: {
  meeting: MeetingDetail;
  path: string;
  onChange: (minutes: Minutes, state: MeetingDetail["minutes_state"]) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ summary: "", attendance: "", decisions: "", content: "" });

  const minutes = meeting.minutes;
  const state = meeting.minutes_state;
  const written = state === "draft" || state === "published";

  function edit() {
    setForm({
      summary: minutes?.summary || "",
      attendance: minutes?.attendance_summary || "",
      decisions: (minutes?.decisions || []).join("\n"),
      content: minutes?.content || "",
    });
    setError(null);
    setEditing(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const saved = await apiPatch<Minutes, Partial<Minutes>>(`${path}/minutes`, {
        summary: form.summary.trim(),
        attendance_summary: form.attendance.trim() || null,
        decisions: form.decisions
          .split("\n")
          .map((item) => item.trim())
          .filter(Boolean),
        content: form.content.trim(),
      });
      onChange(saved, state === "published" ? "published" : "draft");
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save the minutes.");
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    setBusy(true);
    setError(null);
    try {
      onChange(await apiPost<Minutes, Record<string, never>>(`${path}/minutes/publish`, {}), "published");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to publish the minutes.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="panel-card minutes-card">
      <div className="card-head compact">
        <h2>Minutes</h2>
        {!editing && state !== "drafting" ? (
          <div className="minutes-actions">
            {meeting.can_manage ? (
              <button type="button" className={written ? "btn-ghost" : "btn-secondary"} onClick={edit} disabled={busy}>
                {written ? "Edit minutes" : "Write minutes"}
              </button>
            ) : null}
            {meeting.can_publish && state === "draft" ? (
              <button type="button" className="btn-primary" onClick={publish} disabled={busy}>
                {busy ? "Publishing…" : "Publish minutes"}
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {editing ? (
        <form className="form-stack" onSubmit={save}>
          <label>
            Summary
            <textarea rows={3} value={form.summary} onChange={(event) => setForm({ ...form, summary: event.target.value })} required />
          </label>
          <label>
            Attendance
            <input value={form.attendance} onChange={(event) => setForm({ ...form, attendance: event.target.value })} placeholder="e.g. 7 of 9 members present" />
          </label>
          <label>
            Decisions
            <textarea
              rows={5}
              value={form.decisions}
              onChange={(event) => setForm({ ...form, decisions: event.target.value })}
              placeholder="One decision per line"
            />
          </label>
          <label>
            Full minutes
            <textarea rows={12} value={form.content} onChange={(event) => setForm({ ...form, content: event.target.value })} />
          </label>
          <div className="form-actions">
            <button type="button" className="btn-ghost" onClick={() => setEditing(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Save minutes"}
            </button>
          </div>
        </form>
      ) : state === "drafting" ? (
        <p className="status-note is-info" role="status">
          <span className="spinner-dot" aria-hidden="true" />
          Writing a draft from the transcript. This usually takes under a minute, and you can leave this page.
        </p>
      ) : !written ? (
        <p className="muted-copy">
          {meeting.can_manage
            ? "Write them yourself, or add the transcript below and AI will draft them for you to check."
            : "The minutes will appear here once they're published."}
        </p>
      ) : (
        <>
          {minutes?.generation_error ? (
            <p className="status-note is-warning">
              AI couldn&apos;t draft these minutes. {aiErrorText(minutes.generation_error)} The transcript is saved here for you to edit.
            </p>
          ) : state === "draft" ? (
            <p className="status-note is-info">
              {minutes?.generated_by_model
                ? "Drafted by AI. Check names, dates and decisions before you publish."
                : "Only people who manage meetings or publish minutes can see this until it's published."}
            </p>
          ) : null}
          {minutes?.summary ? <p className="minutes-summary">{minutes.summary}</p> : null}
          {minutes?.attendance_summary ? (
            <p className="minutes-attendance">
              <span className="material-symbols-outlined" aria-hidden="true">
                how_to_reg
              </span>
              {minutes.attendance_summary}
            </p>
          ) : null}
          {minutes?.decisions?.length ? (
            <section>
              <h3>Decisions</h3>
              <ul className="minutes-decisions">
                {minutes.decisions.map((decision, index) => (
                  <li key={index}>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      check_circle
                    </span>
                    {decision}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
          {minutes?.content ? (
            <details className="disclosure" open={!minutes.decisions?.length}>
              <summary>Full minutes</summary>
              <MinutesText text={minutes.content} />
            </details>
          ) : null}
        </>
      )}
    </article>
  );
}
