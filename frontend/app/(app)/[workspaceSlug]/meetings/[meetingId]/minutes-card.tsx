"use client";

import { FormEvent, useState } from "react";

import MinutesText from "@/components/meetings/minutes-text";
import { aiErrorText } from "@/lib/ai-error";
import { apiPatch, apiPost } from "@/lib/api";
import { minutesOutline, tidyMinutes, type MeetingDetail, type Minutes } from "@/lib/meeting";

/** The record of the meeting: have AI draft it or write it, correct it, publish it. */
export default function MinutesCard({
  meeting,
  path,
  aiReady,
  onChange,
  onDrafting,
  onNeedTranscript,
}: {
  meeting: MeetingDetail;
  path: string;
  aiReady: boolean;
  onChange: (minutes: Minutes, state: MeetingDetail["minutes_state"]) => void;
  onDrafting: (meeting: MeetingDetail) => void;
  onNeedTranscript: () => void;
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
      attendance: minutes?.attendance_summary || meeting.attendance_line || "",
      decisions: (minutes?.decisions || []).join("\n"),
      content: minutes?.content || minutesOutline(meeting),
    });
    setError(null);
    setEditing(true);
  }

  async function run(work: () => Promise<void>, failed: string) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : failed);
    } finally {
      setBusy(false);
    }
  }

  function draftWithAi() {
    if (!meeting.transcript) return onNeedTranscript();
    const question =
      state === "published"
        ? "Write a new draft from the transcript? The published minutes come down until you publish again."
        : "Write a new draft from the transcript? It replaces the minutes and AI's action items you have now.";
    if (written && !window.confirm(question)) return;
    run(async () => onDrafting(await apiPost<MeetingDetail, Record<string, never>>(`${path}/generate-minutes`, {})), "Unable to draft the minutes.");
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    run(async () => {
      const saved = await apiPatch<Minutes, Partial<Minutes>>(`${path}/minutes`, {
        summary: form.summary.trim(),
        attendance_summary: form.attendance.trim() || null,
        decisions: form.decisions
          .split("\n")
          .map((item) => item.replace(/^\s*[-*•]\s+/, "").trim())
          .filter(Boolean),
        content: tidyMinutes(form.content),
      });
      onChange(saved, state === "published" ? "published" : "draft");
      setEditing(false);
    }, "Unable to save the minutes.");
  }

  function publish() {
    run(
      async () => onChange(await apiPost<Minutes, Record<string, never>>(`${path}/minutes/publish`, {}), "published"),
      "Unable to publish the minutes.",
    );
  }

  const aiButton = (className: string, label: string) => (
    <button type="button" className={className} onClick={draftWithAi} disabled={busy}>
      <span className="material-symbols-outlined" aria-hidden="true">
        auto_awesome
      </span>
      {label}
    </button>
  );

  return (
    <article className="panel-card minutes-card">
      <div className="card-head compact">
        <h2>Minutes</h2>
        {!editing && written ? (
          <div className="minutes-actions">
            {meeting.can_manage && aiReady && meeting.transcript ? aiButton("btn-ghost", "Draft again") : null}
            {meeting.can_manage ? (
              <button type="button" className="btn-ghost" onClick={edit} disabled={busy}>
                Edit minutes
              </button>
            ) : null}
            {meeting.can_publish && state === "draft" ? (
              <button type="button" className="btn-primary" onClick={publish} disabled={busy}>
                {busy ? "Working…" : "Publish minutes"}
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
      {minutes?.generation_error && !editing && state !== "drafting" ? (
        <p className="status-note is-warning">
          AI couldn&apos;t draft these minutes. {aiErrorText(minutes.generation_error)} {written ? "What you had is still here." : "Your transcript is saved."}
        </p>
      ) : null}

      {editing ? (
        <form className="form-stack" onSubmit={save}>
          <label>
            Summary
            <textarea
              rows={3}
              value={form.summary}
              onChange={(event) => setForm({ ...form, summary: event.target.value })}
              placeholder="Two or three sentences on what the meeting was for and what came of it"
              required
            />
          </label>
          <label>
            Attendance
            <input value={form.attendance} onChange={(event) => setForm({ ...form, attendance: event.target.value })} placeholder="e.g. 7 of 9 invited were present." />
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
            <textarea rows={16} value={form.content} onChange={(event) => setForm({ ...form, content: event.target.value })} />
            <small className="field-help">Lines starting with ## are headings and lines starting with - are points. Headings you leave empty are taken out.</small>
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
        meeting.can_manage ? (
          <>
            <p className="muted-copy">
              {!aiReady
                ? "Write them here. The headings are laid out for you."
                : meeting.transcript
                  ? "The transcript is in. AI can draft the minutes from it for you to check."
                  : "Add the transcript and AI drafts the minutes for you to check, or write them yourself."}
            </p>
            <div className="minutes-start">
              {aiReady ? aiButton("btn-primary", busy ? "Starting…" : "Draft with AI") : null}
              <button type="button" className={aiReady ? "btn-secondary" : "btn-primary"} onClick={edit} disabled={busy}>
                Write them myself
              </button>
            </div>
          </>
        ) : (
          <p className="muted-copy">The minutes will appear here once they&apos;re published.</p>
        )
      ) : (
        <>
          {state === "draft" && !minutes?.generation_error ? (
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
