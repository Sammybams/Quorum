"use client";

import { FormEvent, useEffect, useState } from "react";

import { apiPost } from "@/lib/api";
import { formatNaira } from "@/lib/api/public-dues";

export function DuesPayForm({ workspaceSlug, cycleId, amount }: { workspaceSlug: string; cycleId: number; amount: number }) {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Pressing Back from the checkout can restore this page exactly as it was left; free the button.
  useEffect(() => {
    const onShow = (event: PageTransitionEvent) => {
      if (event.persisted) setLoading(false);
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);

  async function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const { checkout_url } = await apiPost<{ checkout_url: string }, { email: string }>(
        `/public/w/${encodeURIComponent(workspaceSlug)}/dues/${cycleId}/checkout`,
        { email: email.trim() },
      );
      window.location.assign(checkout_url); // the button stays busy until the checkout opens
    } catch (err) {
      setError(err instanceof Error ? err.message : "We couldn't start the payment. Try again.");
      setLoading(false);
    }
  }

  return (
    <form className="form-stack pay-form" onSubmit={pay}>
      <label>
        Your email
        <input
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          aria-describedby="pay-email-help"
          required
        />
      </label>
      <p id="pay-email-help" className="pay-help">
        Use the email your association has for you, so the payment is recorded against your name.
      </p>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      <button className="btn-primary wide" type="submit" disabled={loading}>
        {loading ? "Opening secure checkout…" : `Pay ${formatNaira(amount)}`}
      </button>
      <p className="pay-help">You&apos;ll pay on Paystack&apos;s secure page, then come back here for your receipt.</p>
    </form>
  );
}
