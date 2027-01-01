"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { apiGet } from "@/lib/api";
import { MISSING, PageError } from "@/lib/upstream";

type Details = {
  name: string;
  school: string | null;
  checked_on: string;
  checks: Array<{ title: string; text: string }>;
  note: string | null;
};

export function VerifiedMark() {
  return (
    <svg className="verified-mark" viewBox="0 0 24 24" aria-hidden="true">
      <g fill="currentColor">
        <circle cx="12" cy="12" r="8" />
        <circle cx="18.90" cy="12.00" r="4" />
        <circle cx="16.88" cy="16.88" r="4" />
        <circle cx="12.00" cy="18.90" r="4" />
        <circle cx="7.12" cy="16.88" r="4" />
        <circle cx="5.10" cy="12.00" r="4" />
        <circle cx="7.12" cy="7.12" r="4" />
        <circle cx="12.00" cy="5.10" r="4" />
        <circle cx="16.88" cy="7.12" r="4" />
      </g>
      <path d="M7.6 12.4l3 3 5.9-6.3" fill="none" stroke="#fff" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The blue tick beside a name, shown only when someone at Quorum has checked the association. Tap it to see what was checked. */
export default function VerifiedBadge({ verified, address }: { verified?: boolean; address: string }) {
  const [open, setOpen] = useState(false);
  const [details, setDetails] = useState<Details | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false);

  // Public pages can be a little old, so ask again: a badge we took away must not linger.
  useEffect(() => {
    if (!verified) return;
    let current = true;
    apiGet<Details>(`/public/verified/${encodeURIComponent(address)}`)
      .then((found) => current && setDetails(found))
      .catch((err) => {
        if (!current) return;
        setGone(err instanceof PageError && err.digest === MISSING);
        setError("The details didn't load. Refresh the page to try again.");
      });
    return () => {
      current = false;
    };
  }, [verified, address]);

  if (!verified || gone) return null;
  return (
    <>
      <button type="button" className="verified-badge" aria-label="Verified by Quorum. See what we checked." title="Verified by Quorum" onClick={() => setOpen(true)}>
        <VerifiedMark />
      </button>
      {open ? createPortal(<WhyVerified details={details} error={error} onClose={() => setOpen(false)} />, document.body) : null}
    </>
  );
}

function WhyVerified({ details, error, onClose }: { details: Details | null; error: string | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    if (dialog.current && !dialog.current.open) dialog.current.showModal(); // keeps the keyboard inside, and closes with Escape
  }, []);

  return (
    <dialog
      ref={dialog}
      className="verified-dialog"
      aria-labelledby="verified-title"
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
    >
      <div className="verified-dialog-body">
        <VerifiedMark />
        <h2 id="verified-title">{details ? `${details.name} is verified` : error ? "Verified badge" : "Checking…"}</h2>
        {error ? (
          <p role="alert">{error}</p>
        ) : details ? (
          <>
            <p>
              Quorum checked this association on{" "}
              {new Date(details.checked_on).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}.
              {details.school ? ` School: ${details.school}.` : ""}
            </p>
            <ul>
              {details.checks.map((check) => (
                <li key={check.title}>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    check
                  </span>
                  <span>
                    <strong>{check.title}</strong>
                    {check.text}
                  </span>
                </li>
              ))}
            </ul>
            {details.note ? <p className="verified-note">{details.note}</p> : null}
            <p className="field-hint">The badge means we checked who they are. It isn&apos;t a promise about how money is spent.</p>
          </>
        ) : null}
        <button type="button" className="btn-secondary" onClick={onClose}>
          Close
        </button>
      </div>
    </dialog>
  );
}
