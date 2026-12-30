"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiGet } from "@/lib/api";
import { duesPayPath } from "@/lib/app-url";
import { formatNaira, type DuesReceiptData } from "@/lib/api/public-dues";

const TRIES = 6;
const WAIT_MS = 4000;

function paidDate(value: string) {
  // The server sends UTC without a time zone marker.
  const date = new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
  return date.toLocaleString("en-GB", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Shown when a student returns from checkout. Bank transfers can take a moment, so it checks a few times. */
export function DuesReceipt({ workspaceSlug, cycleId, reference }: { workspaceSlug: string; cycleId: string; reference: string }) {
  const [receipt, setReceipt] = useState<DuesReceiptData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(true);
  const run = useRef(0);

  const check = useCallback(async () => {
    const current = ++run.current;
    setChecking(true);
    setError(null);
    let lastError: string | null = null;
    for (let attempt = 0; attempt < TRIES; attempt++) {
      if (attempt) await new Promise((resolve) => window.setTimeout(resolve, WAIT_MS));
      if (current !== run.current) return;
      try {
        const result = await apiGet<DuesReceiptData>(
          `/public/w/${encodeURIComponent(workspaceSlug)}/dues/${encodeURIComponent(cycleId)}/receipts/${encodeURIComponent(reference)}`,
        );
        if (current !== run.current) return;
        lastError = null;
        setReceipt(result);
        if (result.status === "paid") break;
      } catch (err) {
        lastError = err instanceof Error ? err.message : "We couldn't check this payment.";
      }
    }
    if (current !== run.current) return;
    setError(lastError);
    setChecking(false);
  }, [workspaceSlug, cycleId, reference]);

  useEffect(() => {
    check();
    return () => {
      run.current += 1;
    };
  }, [check]);

  if (receipt?.status === "paid") {
    return (
      <section className="donation-card pay-receipt">
        <span className="material-symbols-outlined pay-receipt-icon" aria-hidden="true">
          check_circle
        </span>
        <h1>Dues paid</h1>
        <p>{receipt.workspace_name} has your payment on record.</p>
        <dl>
          {receipt.member_name ? <Row label="Name" value={receipt.member_name} /> : null}
          <Row label="Association" value={receipt.workspace_name} />
          <Row label="For" value={receipt.cycle_name} />
          <Row label="Amount" value={formatNaira(receipt.amount)} />
          {receipt.paid_at ? <Row label="Paid on" value={paidDate(receipt.paid_at)} /> : null}
          <Row label="Reference" value={receipt.reference} />
        </dl>
        <button type="button" className="btn-primary wide" onClick={() => window.print()}>
          Print or save receipt
        </button>
      </section>
    );
  }

  return (
    <section className="donation-card pay-receipt" aria-live="polite">
      <h1>{checking ? "Checking your payment…" : "Payment not confirmed yet"}</h1>
      {checking ? (
        <p>This usually takes a few seconds. Keep this page open.</p>
      ) : (
        <>
          <p>
            {error ||
              "If you finished paying, it may still be on its way. Check again in a few minutes, and don't pay twice."}
          </p>
          <button type="button" className="btn-primary wide" onClick={check}>
            Check again
          </button>
          <a className="btn-ghost wide" href={duesPayPath(workspaceSlug, Number(cycleId))}>
            I didn&apos;t pay. Start over
          </a>
        </>
      )}
      <p className="pay-help">Reference: {reference}</p>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
