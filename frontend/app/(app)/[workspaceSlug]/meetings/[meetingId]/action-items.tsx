"use client";

import { FormEvent, useState } from "react";

import PeoplePicker, { type Person } from "@/components/meetings/people-picker";
import { apiDelete, apiPatch, apiPost } from "@/lib/api";
import { initials, shortDay, taskStatus } from "@/lib/labels";
import type { ActionItem, MeetingDetail } from "@/lib/meeting";

type Changes = { description: string; assigned_to_member_id: number | null; due_date: string | null };

function ItemForm({
  item,
  workspaceId,
  onSave,
  onRemove,
  onClose,
}: {
  item?: ActionItem;
  workspaceId: number;
  onSave: (changes: Changes) => Promise<void>;
  onRemove?: () => Promise<void>;
  onClose: () => void;
}) {
  const [text, setText] = useState(item?.description || "");
  const [owner, setOwner] = useState<Person[]>(
    item?.assigned_to_member_id ? [{ id: item.assigned_to_member_id, name: item.assigned_to_name || "Someone who has left" }] : [],
  );
  const [due, setDue] = useState(item?.due_date || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save that.");
      setBusy(false);
    }
  }

  return (
    <form
      className="form-stack action-item-form"
      onSubmit={(event: FormEvent<HTMLFormElement>) => {
        event.preventDefault();
        run(() => onSave({ description: text.trim(), assigned_to_member_id: owner[0]?.id ?? null, due_date: due || null }));
      }}
    >
      <label>
        What needs doing
        <input value={text} onChange={(event) => setText(event.target.value)} minLength={2} maxLength={500} required />
      </label>
      <div className="action-item-owner">
        <span>Who&apos;s doing it</span>
        <PeoplePicker workspaceId={workspaceId} chosen={owner} onChange={setOwner} label="Who's doing it" single />
      </div>
      <label>
        <span>
          Due <span className="label-optional">(optional)</span>
        </span>
        <input type="date" value={due} onChange={(event) => setDue(event.target.value)} />
      </label>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="form-actions">
        {onRemove ? (
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => window.confirm("Remove this action item and its task?") && run(onRemove)}>
            Remove
          </button>
        ) : null}
        <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </form>
  );
}

/** What people agreed to do. Each one is also on the Tasks page. */
export default function ActionItems({
  meeting,
  workspaceId,
  path,
  emailsFrom,
  onChange,
}: {
  meeting: MeetingDetail;
  workspaceId: number;
  path: string;
  /** How people hear about their tasks, e.g. "in Quorum and by email from you@gmail.com" */
  emailsFrom: string;
  onChange: (items: ActionItem[]) => void;
}) {
  const [open, setOpen] = useState<number | "new" | null>(null);
  const items = meeting.action_items;
  const published = meeting.minutes_state === "published";

  return (
    <article className="panel-card">
      <div className="card-head compact">
        <h2>Action items</h2>
        {meeting.can_manage && open === null ? (
          <button type="button" className="btn-ghost" onClick={() => setOpen("new")}>
            Add one
          </button>
        ) : null}
      </div>
      {meeting.can_manage && (items.length || open === "new") ? (
        <p className="muted-copy action-items-note">
          {published ? `When you give one to somebody, they're told ${emailsFrom}.` : `People are told ${emailsFrom} when the minutes are published.`}
        </p>
      ) : null}
      {open === "new" ? (
        <ItemForm
          workspaceId={workspaceId}
          onSave={async (changes) => onChange([await apiPost<ActionItem, Changes>(`${path}/action-items`, changes), ...items])}
          onClose={() => setOpen(null)}
        />
      ) : null}
      {!items.length && open !== "new" ? <p className="muted-copy">None yet. AI picks these out of the transcript, or add your own.</p> : null}
      <ul className="action-items">
        {items.map((item) => {
          if (open === item.id) {
            return (
              <li key={item.id} className="is-editing">
                <ItemForm
                  item={item}
                  workspaceId={workspaceId}
                  onSave={async (changes) => {
                    const saved = await apiPatch<ActionItem, Changes>(`${path}/action-items/${item.id}`, changes);
                    onChange(items.map((one) => (one.id === saved.id ? saved : one)));
                  }}
                  onRemove={async () => {
                    await apiDelete(`${path}/action-items/${item.id}`);
                    onChange(items.filter((one) => one.id !== item.id));
                  }}
                  onClose={() => setOpen(null)}
                />
              </li>
            );
          }
          const status = taskStatus(item.status);
          return (
            <li key={item.id}>
              <span className="people-avatar" aria-hidden="true">
                {item.assigned_to_name ? initials(item.assigned_to_name) : "?"}
              </span>
              <div>
                <strong>{item.description}</strong>
                <p>
                  {item.assigned_to_name || "Nobody assigned"}
                  {item.due_date ? ` · due ${shortDay(item.due_date)}` : ""}
                </p>
              </div>
              <div className="action-item-side">
                <span className={`status-pill plain ${status.tone}`}>{status.label}</span>
                {meeting.can_manage && open === null ? (
                  <button type="button" className="text-link-button" aria-label={`Edit ${item.description}`} onClick={() => setOpen(item.id)}>
                    Edit
                  </button>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </article>
  );
}
