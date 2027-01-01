"use client";

import { ChangeEvent, useCallback, useEffect, useState } from "react";

import { apiDelete, apiDownload, apiGet, apiPost, apiUpload } from "@/lib/api";

export type ReviewRequest = {
  workspace_id: number;
  name: string;
  slug: string;
  status: "pending" | "verified" | "declined" | "changed";
  school: string | null;
  proof: string | null;
  link: string | null;
  reason: string | null;
  requested_at: string | null;
  created_at: string;
  owner_name: string | null;
  owner_email: string | null;
  owner_email_confirmed: boolean;
  members: number;
};

type EvidenceFile = { id: number; name: string; size: number; uploaded_by: string | null };
type Check = { kind: string; found: string };
type PastReview = {
  id: number;
  decision: "verified" | "declined";
  name: string;
  slug: string;
  checks: Check[];
  public_note: string | null;
  private_note: string | null;
  reason: string | null;
  reviewer: string | null;
  created_at: string;
  files: EvidenceFile[];
};
type FullRecord = { waiting_files: EvidenceFile[]; reviews: PastReview[] };

const STATUS = { pending: "Waiting", verified: "Verified", declined: "Not verified", changed: "Changed since we checked" };

// Matches CHECKS in app/verification.py. People who tap the badge see the title, never what was found.
const CHECKS = [
  { kind: "school_page", title: "Listed by the school", hint: "Which page or notice names them?" },
  { kind: "school_staff", title: "Confirmed by school staff", hint: "Who did you speak to, when, and what did they say?" },
  { kind: "officer", title: "Run by an officer", hint: "How do you know the owner holds office?" },
  { kind: "document", title: "Official document seen", hint: "What is it, and who signed it?" },
  { kind: "official_pages", title: "Matches its official pages", hint: "Which page points to this account?" },
];
const TITLES = Object.fromEntries(CHECKS.map((check) => [check.kind, check.title]));
const MAX_BYTES = 4_000_000;

const day = (value: string | null) =>
  value ? new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";

export default function ReviewCard({ item, onDone }: { item: ReviewRequest; onDone: () => void }) {
  const [open, setOpen] = useState(item.status === "pending");
  return (
    <article className="panel-card">
      <p className="eyebrow">{STATUS[item.status]}</p>
      <h2>{item.name}</h2>
      <dl className="review-facts">
        <dt>Public page</dt>
        <dd>
          <a href={`/portal/${item.slug}`} target="_blank" rel="noreferrer">
            /{item.slug}
          </a>
        </dd>
        <dt>School</dt>
        <dd>{item.school}</dd>
        <dt>Owner</dt>
        <dd>
          {item.owner_name} · {item.owner_email} ({item.owner_email_confirmed ? "confirmed" : "not confirmed"})
        </dd>
        <dt>Members</dt>
        <dd>{item.members}</dd>
        <dt>Joined Quorum</dt>
        <dd>{day(item.created_at)}</dd>
        <dt>Asked</dt>
        <dd>{day(item.requested_at)}</dd>
        <dt>What they said</dt>
        <dd>{item.proof}</dd>
        {item.link ? (
          <>
            <dt>Link</dt>
            <dd>
              <a href={item.link} target="_blank" rel="noopener noreferrer nofollow">
                {item.link}
              </a>
            </dd>
          </>
        ) : null}
      </dl>
      {open ? (
        <Review item={item} onDone={onDone} />
      ) : (
        <button type="button" className="btn-secondary" onClick={() => setOpen(true)}>
          Open the record
        </button>
      )}
    </article>
  );
}

function Review({ item, onDone }: { item: ReviewRequest; onDone: () => void }) {
  const path = `/verification/${item.workspace_id}`;
  const [record, setRecord] = useState<FullRecord | null>(null);
  const [found, setFound] = useState<Record<string, string>>({});
  const [publicNote, setPublicNote] = useState("");
  const [privateNote, setPrivateNote] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => apiGet<FullRecord>(path).then(setRecord), [path]);

  const attempt = useCallback(async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't save. Try again.");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    attempt(load);
  }, [attempt, load]);

  function addFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setError("Files can be up to 4 MB.");
      return;
    }
    attempt(async () => {
      await apiUpload(`${path}/files?name=${encodeURIComponent(file.name.slice(-200))}`, file);
      await load();
    });
  }

  const decide = (approve: boolean) =>
    attempt(async () => {
      await apiPost(path, {
        approve,
        checks: approve ? Object.entries(found).map(([kind, text]) => ({ kind, found: text.trim() })) : [],
        public_note: publicNote.trim() || undefined,
        private_note: privateNote.trim() || undefined,
        reason: reason.trim() || undefined,
        name: item.name,
        slug: item.slug,
      });
      setFound({});
      setPublicNote("");
      setPrivateNote("");
      setReason("");
      await load();
      onDone();
    });

  const checks = Object.values(found);
  const ready = checks.length > 0 && checks.every((text) => text.trim().length >= 5) && Boolean(record?.waiting_files.length);

  return (
    <>
      <div className="form-stack">
        {item.status === "verified" ? null : (
          <>
            <h3>What did you check?</h3>
            {CHECKS.map((check) => (
              <div key={check.kind} className="review-check">
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={check.kind in found}
                    onChange={(event) =>
                      setFound((now) => {
                        const { [check.kind]: _removed, ...rest } = now;
                        return event.target.checked ? { ...rest, [check.kind]: "" } : rest;
                      })
                    }
                  />
                  {check.title}
                </label>
                {check.kind in found ? (
                  <textarea
                    rows={2}
                    aria-label={`What you found: ${check.title}`}
                    placeholder={check.hint}
                    value={found[check.kind]}
                    onChange={(event) => setFound((now) => ({ ...now, [check.kind]: event.target.value }))}
                    maxLength={1000}
                  />
                ) : null}
              </div>
            ))}
            <p className="field-hint">The public sees which ones you ticked. Only the team sees what you write under them.</p>
          </>
        )}

        <h3>{item.status === "verified" ? "New evidence" : "Evidence"}</h3>
        <Files files={record?.waiting_files || []} onRemove={(id) => attempt(async () => (await apiDelete(`${path}/files/${id}`), load()))} />
        <label>
          Add a screenshot, photo or PDF (up to 4 MB)
          <input type="file" accept="application/pdf,image/png,image/jpeg" onChange={addFile} disabled={busy} />
        </label>

        {item.status === "verified" ? null : (
          <label>
            Note for the public (optional)
            <input value={publicNote} onChange={(event) => setPublicNote(event.target.value)} maxLength={300} placeholder="Shown when someone taps the badge. Don't name anyone." />
          </label>
        )}
        <label>
          Note for the team (optional)
          <textarea rows={2} value={privateNote} onChange={(event) => setPrivateNote(event.target.value)} maxLength={2000} />
        </label>
        <label>
          Reason, if you {item.status === "verified" ? "remove the badge" : "say no"} (they&apos;ll see this)
          <textarea rows={2} value={reason} onChange={(event) => setReason(event.target.value)} maxLength={500} />
        </label>
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        <div className="form-actions">
          <button type="button" className="btn-secondary" disabled={busy || !reason.trim()} onClick={() => decide(false)}>
            {item.status === "verified" ? "Remove the badge" : "Say no"}
          </button>
          {item.status === "verified" ? null : (
            <button type="button" className="btn-primary" disabled={busy || !ready} onClick={() => decide(true)}>
              Verify
            </button>
          )}
        </div>
        {item.status === "verified" || ready ? null : (
          <p className="field-hint">To verify, tick at least one check, say what you found, and add a file.</p>
        )}
      </div>

      {record?.reviews.map((review) => (
        <section key={review.id} className="review-past">
          <strong>
            {review.decision === "verified" ? "Verified" : "Not verified"} by {review.reviewer || "someone no longer on Quorum"}, {day(review.created_at)}
          </strong>
          {review.name !== item.name || review.slug !== item.slug ? (
            <span>
              It was called {review.name} (/{review.slug}) then.
            </span>
          ) : null}
          {review.checks.map((check) => (
            <span key={check.kind}>
              {TITLES[check.kind] || check.kind}: {check.found}
            </span>
          ))}
          {review.reason ? <span>Reason: {review.reason}</span> : null}
          {review.public_note ? <span>Public note: {review.public_note}</span> : null}
          {review.private_note ? <span>Team note: {review.private_note}</span> : null}
          <Files files={review.files} />
        </section>
      ))}
    </>
  );
}

function Files({ files, onRemove }: { files: EvidenceFile[]; onRemove?: (id: number) => void }) {
  const [error, setError] = useState<string | null>(null);
  if (!files.length) return null;
  return (
    <ul className="review-files">
      {files.map((file) => (
        <li key={file.id}>
          <button
            type="button"
            className="link-button"
            onClick={() => apiDownload(`/verification/files/${file.id}`, file.name).catch((err) => setError(err instanceof Error ? err.message : "That file didn't download."))}
          >
            {file.name}
          </button>
          {onRemove ? (
            <button type="button" className="btn-ghost-sm" onClick={() => onRemove(file.id)}>
              Remove
            </button>
          ) : null}
        </li>
      ))}
      {error ? <li className="form-error">{error}</li> : null}
    </ul>
  );
}
