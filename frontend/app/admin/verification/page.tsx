"use client";

import { useCallback, useEffect, useState } from "react";

import { apiGet } from "@/lib/api";

import ReviewCard, { type ReviewRequest } from "./review-card";

export default function ReviewAssociationsPage() {
  const [requests, setRequests] = useState<ReviewRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      apiGet<ReviewRequest[]>("/verification")
        .then(setRequests)
        .catch((err) => setError(err instanceof Error ? err.message : "The list didn't load. Refresh the page.")),
    [],
  );

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="review-section">
      <header className="page-head">
        <h1>Associations</h1>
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
    </div>
  );
}
