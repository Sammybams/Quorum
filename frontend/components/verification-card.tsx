"use client";

import { FormEvent, useEffect, useState } from "react";

import SchoolField from "@/components/school-field";
import { apiGet, apiPost } from "@/lib/api";

type Verification = { status: "none" | "pending" | "verified" | "declined" | "changed"; school: string | null; reason: string | null };

/** Ask for the Verified badge, and see how that's going. */
export default function VerificationCard({ workspaceId }: { workspaceId: number }) {
  const path = `/workspaces/${workspaceId}/verification`;
  const [state, setState] = useState<Verification | null>(null);
  const [school, setSchool] = useState("");
  const [proof, setProof] = useState("");
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    apiGet<Verification>(path)
      .then((found) => {
        if (!current) return;
        setState(found);
        setSchool(found.school || "");
      })
      .catch(() => undefined); // not allowed to ask, or offline: the rest of the page still works
    return () => {
      current = false;
    };
  }, [path]);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setState(await apiPost<Verification, { school: string; proof: string; link?: string }>(path, { school, proof, link: link.trim() || undefined }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "We couldn't send your request. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!state) return null;

  return (
    <article className="panel-card">
      <p className="eyebrow">Verified badge</p>
      {state.status === "verified" ? (
        <>
          <h2>You&apos;re verified</h2>
          <p>Members see the badge on your public page and wherever they pay.</p>
        </>
      ) : state.status === "pending" ? (
        <>
          <h2>We&apos;re checking your association</h2>
          <p>We&apos;ll tell you here and by email. You can keep using Quorum while you wait.</p>
        </>
      ) : (
        <>
          <h2>Show members you&apos;re the real one</h2>
          <p>We check who you are, then put a blue tick on your public page and wherever members pay. People can tap it to see which checks you passed. It&apos;s optional.</p>
          {state.status === "declined" ? (
            <p className="status-note is-warning">We couldn&apos;t verify you last time. {state.reason}</p>
          ) : null}
          {state.status === "changed" ? (
            <p className="status-note is-warning">Your name or web address changed since we checked, so we need to check again.</p>
          ) : null}
          <form className="form-stack" onSubmit={ask}>
            <SchoolField value={school} onChange={setSchool} />
            <label>
              How can we check?
              <textarea
                rows={3}
                value={proof}
                onChange={(event) => setProof(event.target.value)}
                placeholder="For example: our staff adviser's name and office, or a school page that lists our officers"
                minLength={10}
                maxLength={1000}
                required
              />
              <small className="field-hint">A school email helps, but you don&apos;t need one. Don&apos;t send ID numbers or passwords.</small>
            </label>
            <label>
              Link (optional)
              <input type="url" value={link} onChange={(event) => setLink(event.target.value)} placeholder="https://" maxLength={2000} />
            </label>
            {error ? (
              <p className="form-error" role="alert">
                {error}
              </p>
            ) : null}
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "Sending…" : "Ask to be verified"}
            </button>
          </form>
        </>
      )}
    </article>
  );
}
