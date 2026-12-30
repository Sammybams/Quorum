"use client";

import { FormEvent, useState } from "react";

import { apiGet, apiPost } from "@/lib/api";
import type { MeetingDetail, MeetingTools } from "@/lib/meeting";
import { SAMPLE_TRANSCRIPT } from "@/lib/sample-transcript";

// Matches MAX_TRANSCRIPT_CHARS on the server.
const MAX_CHARS = 200_000;

type Recording = { id: string; title?: string | null; date?: string | null; duration_minutes?: number | null };

/** What was said, and turning it into draft minutes. */
export default function TranscriptCard({
  meeting,
  tools,
  workspaceId,
  path,
  open,
  onChange,
}: {
  meeting: MeetingDetail;
  tools: MeetingTools;
  workspaceId: number;
  path: string;
  open: boolean;
  onChange: (meeting: MeetingDetail) => void;
}) {
  const [text, setText] = useState(meeting.transcript || "");
  const [recordings, setRecordings] = useState<Recording[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const length = text.trim().length;
  const tooLong = length > MAX_CHARS;
  const working = busy !== null || meeting.minutes_state === "drafting";

  async function run(name: string, work: () => Promise<void>, failed: string) {
    setBusy(name);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : failed);
    } finally {
      setBusy(null);
    }
  }

  async function bringIn(step: string, payload: Record<string, string>) {
    const updated = await apiPost<MeetingDetail, Record<string, string>>(`${path}/${step}`, payload);
    setText(updated.transcript || "");
    setRecordings(null);
    onChange(updated);
  }

  function replaceIsFine() {
    const written = meeting.minutes_state === "draft" || meeting.minutes_state === "published";
    return !written || window.confirm("This replaces the minutes you have now with a new draft. Carry on?");
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!replaceIsFine()) return;
    // Unchanged text only needs a new draft.
    const same = text.trim() === (meeting.transcript || "").trim();
    run(
      "save",
      () => (same ? bringIn("generate-minutes", {}) : bringIn("transcript", { transcript: text })),
      "Unable to draft the minutes.",
    );
  }

  return (
    <details className="panel-card disclosure transcript-card" open={open}>
      <summary>
        <h2>Transcript</h2>
        <span className="muted-copy">{meeting.transcript ? "Saved" : "Add one to have AI draft the minutes"}</span>
      </summary>
      {tools.fireflies_connected || (tools.google_connected || tools.my_google_calendar ? meeting.virtual_link_provider === "google_meet" : false) || tools.is_demo ? (
        <div className="transcript-sources">
          {(tools.google_connected || tools.my_google_calendar) && meeting.virtual_link_provider === "google_meet" ? (
            <button
              type="button"
              className="btn-secondary"
              disabled={working}
              onClick={() => replaceIsFine() && run("google", () => bringIn("sync-transcript/google", {}), "Unable to get the transcript.")}
            >
              {busy === "google" ? "Getting it…" : "Get it from Google Meet"}
            </button>
          ) : null}
          {tools.fireflies_connected ? (
            <button
              type="button"
              className="btn-secondary"
              disabled={working}
              onClick={() =>
                run(
                  "recordings",
                  async () => setRecordings(await apiGet<Recording[]>(`/workspaces/${workspaceId}/integrations/fireflies/transcripts`)),
                  "Unable to load your recordings.",
                )
              }
            >
              {busy === "recordings" ? "Looking…" : "Import from Fireflies"}
            </button>
          ) : null}
          {tools.is_demo ? (
            <button type="button" className="btn-secondary" disabled={working} onClick={() => setText(SAMPLE_TRANSCRIPT.trim())}>
              Use a sample transcript
            </button>
          ) : null}
        </div>
      ) : null}
      {recordings ? (
        recordings.length === 0 ? (
          <p className="muted-copy">No recordings in your Fireflies account yet.</p>
        ) : (
          <ul className="fireflies-list">
            {recordings.map((item) => (
              <li key={item.id}>
                <span>
                  <strong>{item.title || "Untitled recording"}</strong>
                  <small>
                    {item.date ? new Date(`${item.date}Z`).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "Date unknown"}
                    {item.duration_minutes ? ` · ${Math.round(item.duration_minutes)} min` : ""}
                  </small>
                </span>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={working}
                  onClick={() =>
                    replaceIsFine() && run(item.id, () => bringIn("sync-transcript/fireflies", { transcript_id: item.id }), "Unable to import it.")
                  }
                >
                  {busy === item.id ? "Importing…" : "Import"}
                </button>
              </li>
            ))}
          </ul>
        )
      ) : null}
      <form className="form-stack" onSubmit={save}>
        <label>
          Paste the transcript
          <textarea rows={10} value={text} onChange={(event) => setText(event.target.value)} minLength={10} required />
        </label>
        {tooLong ? (
          <p className="muted-copy is-over-limit">
            This is {length.toLocaleString()} characters. Transcripts can be up to {MAX_CHARS.toLocaleString()} (about five hours of talk).
          </p>
        ) : null}
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        <div>
          <button className="btn-primary" disabled={working || !length || tooLong} type="submit">
            {busy === "save" ? "Saving…" : "Save and draft minutes"}
          </button>
        </div>
      </form>
    </details>
  );
}
