"use client";

import { FormEvent, useState } from "react";

import type { DuesCycle } from "./dues-shared";
import { naira } from "./dues-shared";

export type DuesValues = { name: string; amount: number; deadline: string | null };

/** The fields for new dues, and for editing them. */
export default function DuesForm({
  dues,
  memberCount,
  amountFixed = false,
  busy,
  onSave,
  onCancel,
}: {
  dues?: DuesCycle;
  memberCount: number;
  /** Someone has already paid, so the amount can't change. */
  amountFixed?: boolean;
  busy: boolean;
  onSave: (values: DuesValues) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(dues?.name ?? "");
  const [amount, setAmount] = useState(dues ? String(dues.amount) : "");
  const [deadline, setDeadline] = useState(dues?.deadline?.slice(0, 10) ?? "");
  const each = Number(amount);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSave({ name: name.trim(), amount: each, deadline: deadline || null });
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <label>
        Name
        <input placeholder="2026 Session dues" value={name} onChange={(event) => setName(event.target.value)} required minLength={2} maxLength={160} autoFocus />
      </label>
      <label>
        Amount each member pays (NGN)
        <input min="1" step="any" type="number" value={amount} onChange={(event) => setAmount(event.target.value)} disabled={amountFixed} required />
        <span className="field-help">
          {amountFixed
            ? "This can't change because payments are already recorded. For a different amount, create new dues."
            : memberCount > 0
              ? `Everyone on your Members page owes this: ${memberCount} ${memberCount === 1 ? "person" : "people"}${each > 0 ? `, ${naira(each * memberCount)} in total` : ""}. New members are added automatically.`
              : "Everyone on your Members page will owe this."}
        </span>
      </label>
      <label>
        Due date (optional)
        <input type="date" value={deadline} onChange={(event) => setDeadline(event.target.value)} />
        <span className="field-help">Members can still pay after this date. To stop payments, close the dues.</span>
      </label>
      <div className="form-actions">
        <button type="button" className="btn-ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "Saving…" : dues ? "Save changes" : "Create dues"}
        </button>
      </div>
    </form>
  );
}
