"use client";

import { useEffect, useState } from "react";

import { apiPost } from "@/lib/api";

/** For an owner who hasn't confirmed their email yet: what it holds back, and another link if they need one. */
export default function ConfirmEmailBanner({
  email,
  why = "Confirm your email to invite people and collect money.",
  onRecheck,
}: {
  email: string;
  why?: string;
  onRecheck?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  // They'll confirm in another tab, so look again when they come back to this one.
  useEffect(() => {
    if (!onRecheck) return;
    window.addEventListener("focus", onRecheck);
    return () => window.removeEventListener("focus", onRecheck);
  }, [onRecheck]);

  async function sendAgain() {
    setBusy(true);
    try {
      setNote((await apiPost<{ message: string }, Record<string, never>>("/auth/resend-verification", {})).message);
      onRecheck?.();
    } catch (err) {
      setNote(err instanceof Error ? err.message : "We couldn't send the link. Try again in a moment.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="status-note is-warning two-step-banner">
      <strong>{why}</strong>{" "}
      <span role="status">{note || `Open the link we sent to ${email}.`}</span>{" "}
      <button type="button" className="link-button" onClick={sendAgain} disabled={busy}>
        {busy ? "Sending…" : "Send it again"}
      </button>
    </div>
  );
}
