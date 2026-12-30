"use client";

import { ChangeEvent, FormEvent, useRef, useState } from "react";

import { apiGet, apiPost, apiUpload } from "@/lib/api";
import type { MeetingDetail, MeetingTools } from "@/lib/meeting";
import { SAMPLE_TRANSCRIPT } from "@/lib/sample-transcript";

// Match the server's limits.
const MAX_CHARS = 200_000;
const MAX_FILE_BYTES = 4_000_000;
const FILE_KINDS = ["docx", "pdf", "txt", "md", "vtt", "srt"];

type Recording = { id: string; title?: string | null; date?: string | null; duration_minutes?: number | null };

/** What was said: from a file, the call, a recording, or pasted in. */
export default function TranscriptCard({
  meeting,
  tools,
  workspaceId,
  path,
  open,
  onToggle,
  onChange,
}: {
  meeting: MeetingDetail;
  tools: MeetingTools;
  workspaceId: number;
  path: string;
  open: boolean;
  onToggle: (open: boolean) => void;
  onChange: (meeting: MeetingDetail) => void;
}) {
  const [text, setText] = useState(meeting.transcript || "");
  const [fileName, setFileName] = useState<string | null>(null);
  const [recordings, setRecordings] = useState<Recording[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const length = text.trim().length;
  const tooLong = length > MAX_CHARS;
  const working = busy !== null || meeting.minutes_state === "drafting";
  const changed = text.trim() !== (meeting.transcript || "").trim();
  const fromMeet = (tools.google_connected || tools.my_google_calendar) && meeting.virtual_link_provider === "google_meet";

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

  async function bringIn(step: string, payload: Record<string, string | boolean>) {
    const updated = await apiPost<MeetingDetail, Record<string, string | boolean>>(`${path}/${step}`, payload);
    setText(updated.transcript || "");
    setFileName(null);
    setRecordings(null);
    onChange(updated);
  }

  function readFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so the same file can be chosen again
    if (!file) return;
    const kind = file.name.split(".").pop()?.toLowerCase() || "";
    if (!FILE_KINDS.includes(kind)) {
      setError(kind === "doc" ? "That's an older Word file. Open it in Word, save it as .docx, then upload that." : "Choose a Word (.docx), PDF, text or captions file (.txt, .vtt, .srt).");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setError("Files can be up to 4 MB. Save it as a text or Word file, or paste the text instead.");
      return;
    }
    run(
      "file",
      async () => {
        const read = await apiUpload<{ text: string }>(`${path}/transcript-file?kind=${kind}`, file);
        setText(read.text);
        setFileName(file.name);
      },
      "Unable to read that file.",
    );
  }

  function replaceIsFine() {
    const written = meeting.minutes_state === "draft" || meeting.minutes_state === "published";
    return !written || !tools.ai_ready || window.confirm("AI will write a new draft, replacing the minutes you have now. Carry on?");
  }

  function saveAndDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tools.ai_ready) return saveOnly();
    if (!replaceIsFine()) return;
    // Unchanged text only needs a new draft.
    run("draft", () => (changed ? bringIn("transcript", { transcript: text }) : bringIn("generate-minutes", {})), "Unable to draft the minutes.");
  }

  function saveOnly() {
    run("save", () => bringIn("transcript", { transcript: text, draft: false }), "Unable to save the transcript.");
  }

  return (
    <details id="transcript" className="panel-card disclosure transcript-card" open={open} onToggle={(event) => onToggle(event.currentTarget.open)}>
      <summary>
        <h2>Transcript</h2>
        <span className="muted-copy">
          {meeting.transcript ? "Saved. Only people who manage meetings or publish minutes can see it" : "What was said, for the minutes"}
        </span>
      </summary>
      <div className="transcript-sources">
        <input ref={picker} type="file" accept={FILE_KINDS.map((kind) => `.${kind}`).join(",")} hidden onChange={readFile} aria-label="Transcript file" />
        <button type="button" className="btn-secondary" disabled={working} onClick={() => picker.current?.click()}>
          <span className="material-symbols-outlined" aria-hidden="true">
            upload_file
          </span>
          {busy === "file" ? "Reading it…" : "Upload a file"}
        </button>
        {fromMeet ? (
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
      </div>
      {tools.is_demo && !meeting.transcript && !text ? (
        <p className="muted-copy transcript-demo">
          Just looking around?{" "}
          <button type="button" className="text-link-button" disabled={working} onClick={() => setText(SAMPLE_TRANSCRIPT.trim())}>
            Try a made-up transcript
          </button>
          . It&apos;s only offered in this demo.
        </p>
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
      <form className="form-stack" onSubmit={saveAndDraft}>
        {fileName ? <p className="status-note is-info">This is what we read from {fileName}. Check it looks right.</p> : null}
        <label>
          {fileName || meeting.transcript ? "The transcript" : "Or paste it here"}
          <textarea
            rows={10}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={"Ada Obi: Good evening everyone…\nBola Ade: I'll book the hall by Friday."}
            minLength={10}
            required
          />
          <small className="field-help">With names before what each person said, we can tell who was there and who took on what.</small>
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
        <div className="minutes-start">
          <button className="btn-primary" disabled={working || !length || tooLong || (!tools.ai_ready && !changed)} type="submit">
            {tools.ai_ready ? (
              <span className="material-symbols-outlined" aria-hidden="true">
                auto_awesome
              </span>
            ) : null}
            {busy === "draft" || busy === "save" ? "Saving…" : tools.ai_ready ? "Draft minutes with AI" : "Save transcript"}
          </button>
          {tools.ai_ready && changed && length ? (
            <button type="button" className="btn-ghost" disabled={working || length < 10 || tooLong} onClick={saveOnly}>
              Just save it
            </button>
          ) : null}
        </div>
      </form>
    </details>
  );
}
