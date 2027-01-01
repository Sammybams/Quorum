"use client";

import { FormEvent, useEffect, useState } from "react";

import CodeField from "@/components/code-field";
import { apiGet, apiPost } from "@/lib/api";

type Role = "creator" | "reviewer";
type Person = { user_id: number; full_name: string; email: string; role: Role; ready: boolean; added_by: string | null };

const ROLE = { creator: "Creator", reviewer: "Reviewer" };

/** Who checks associations. Only creators can open this, and every change needs a fresh code. */
export default function TeamPage() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");
  const [removing, setRemoving] = useState<Person | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    apiGet<Person[]>("/team")
      .then(setPeople)
      .catch((err) => setError(err instanceof Error ? err.message : "The team didn't load. Refresh the page."));
  }, []);

  async function change(event: FormEvent, send: () => Promise<Person[]>, done: string) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      setPeople(await send());
      setNote(done);
      setEmail("");
      setRemoving(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't save. Try again.");
    } finally {
      setCode("");
      setBusy(false);
    }
  }

  const messages = (
    <>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {note ? (
        <p className="status-note" role="status">
          {note}
        </p>
      ) : null}
    </>
  );

  return (
    <div className="review-section">
      <header className="page-head">
        <h1>Team</h1>
        <p>Reviewers check associations. Creators can also add and remove people here.</p>
      </header>

      <article className="panel-card">
        {!people ? (
          <p>{error ? "" : "Loading…"}</p>
        ) : (
          people.map((person) => (
            <div key={person.user_id} className="team-row">
              <span>
                <strong>{person.full_name}</strong> · {ROLE[person.role]}
                <small>
                  {person.email}
                  {person.added_by ? ` · added by ${person.added_by}` : ""}
                </small>
                {person.ready ? null : <small>Can&apos;t start until they turn on two-step sign-in.</small>}
              </span>
              <button
                type="button"
                className="btn-ghost-sm"
                onClick={() => {
                  setRemoving(person);
                  setCode("");
                  setError(null);
                  setNote(null);
                }}
              >
                Remove
              </button>
            </div>
          ))
        )}
      </article>

      {removing ? (
        <article className="panel-card">
          <h2>Remove {removing.full_name}?</h2>
          <p>They lose access straight away. Their past reviews are kept.</p>
          <form
            className="form-stack"
            onSubmit={(event) =>
              change(event, () => apiPost(`/team/${removing.user_id}/remove`, { code }), `${removing.full_name} was removed.`)
            }
          >
            <CodeField value={code} onChange={setCode} />
            {messages}
            <div className="form-actions">
              <button type="button" className="btn-ghost" onClick={() => setRemoving(null)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? "Removing…" : "Remove"}
              </button>
            </div>
          </form>
        </article>
      ) : (
        <article className="panel-card">
          <h2>Add someone</h2>
          <p>They need a Quorum account first. To change someone&apos;s role, add them again with the new one.</p>
          <form
            className="form-stack"
            onSubmit={(event) => change(event, () => apiPost("/team", { email: email.trim(), role, code }), `${email.trim()} is now a ${role}.`)}
          >
            <label>
              Their email
              <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
            </label>
            <label>
              Role
              <select value={role} onChange={(event) => setRole(event.target.value as Role)}>
                <option value="reviewer">Reviewer: checks associations</option>
                <option value="creator">Creator: also manages the team</option>
              </select>
            </label>
            <CodeField value={code} onChange={setCode} />
            {messages}
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Save"}
            </button>
          </form>
        </article>
      )}
    </div>
  );
}
