"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import { apiPost } from "@/lib/api";

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token");
  const [state, setState] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [message, setMessage] = useState("Checking your link…");

  useEffect(() => {
    async function run() {
      if (!token) {
        setState("error");
        setMessage("This link isn't complete. Open it again from the email.");
        return;
      }
      setState("loading");
      try {
        const result = await apiPost<{ message: string }, { token: string }>("/auth/verify-email", { token });
        setState("success");
        setMessage(result.message);
      } catch (err) {
        setState("error");
        setMessage(err instanceof Error ? err.message : "We couldn't confirm your email. Try the link again.");
      }
    }
    run();
  }, [token]);

  return (
    <div className="auth-card">
      <div className="auth-card-head">
        <p className="eyebrow">Your email</p>
        <h2>{state === "success" ? "Email confirmed" : "Confirm your email"}</h2>
        <p>{message}</p>
      </div>
      <div className="form-actions">
        <Link href="/login" className="btn-primary">
          Continue
        </Link>
      </div>
    </div>
  );
}

function VerifyEmailFallback() {
  return (
    <div className="auth-card">
      <div className="auth-card-head">
        <p className="eyebrow">Your email</p>
        <h2>Confirm your email</h2>
        <p>Checking your link…</p>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <main className="auth-screen">
      <section className="auth-form-area auth-form-area-centered">
        <Suspense fallback={<VerifyEmailFallback />}>
          <VerifyEmailContent />
        </Suspense>
      </section>
    </main>
  );
}
