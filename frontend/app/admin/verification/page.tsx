"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import BrandWordmark from "@/components/brand-wordmark";
import { apiGet, apiPost } from "@/lib/api";

type Request = {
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

const STATUS = { pending: "Waiting", verified: "Verified", declined: "Not verified", changed: "Changed since we checked" };

const day = (value: string | null) =>
  value ? new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";

/** For the Quorum team only; the server refuses everyone else. */
export default function ReviewAssociationsPage() {
  const [requests, setRequests] = useState<Request[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      apiGet<Request[]>("/verification")
        .then(setRequests)
        .catch((err) => setError(err instanceof Error ? err.message : "The list didn't load. Refresh the page.")),
    [],
  );

  useEffect(() => {
    load();
  }, [load]);

  return (
    <main className="review-page">
      <Link className="wordmark" href="/">
        <BrandWordmark />
      </Link>
      <header className="page-head">
        <h1>Review associations</h1>
        <p>Check each one with the school or a staff adviser yourself. Don&apos;t rely only on what they wrote.</p>
      </header>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : !requests ? (
        <p>Loading…</p>
      ) : requests.length === 0 ? (
        <p>Nobody has asked to be verified yet.</p>
      ) : (
        requests.map((item) => <ReviewCard key={item.workspace_id} item={item} onDone={load} />)
      )}
    </main>
  );
}

function ReviewCard({ item, onDone }: { item: Request; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      await apiPost(`/verification/${item.workspace_id}`, { approve, reason: reason.trim() || undefined, name: item.name, slug: item.slug });
      setReason("");
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't save. Try again.");
    } finally {
      setBusy(false);
    }
  }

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
        {item.reason ? (
          <>
            <dt>Last reason</dt>
            <dd>{item.reason}</dd>
          </>
        ) : null}
      </dl>
      <div className="form-stack">
        <label>
          Reason, if you say no (they&apos;ll see this)
          <textarea rows={2} value={reason} onChange={(event) => setReason(event.target.value)} maxLength={500} />
        </label>
      </div>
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
          <button type="button" className="btn-primary" disabled={busy} onClick={() => decide(true)}>
            Verify
          </button>
        )}
      </div>
    </article>
  );
}
