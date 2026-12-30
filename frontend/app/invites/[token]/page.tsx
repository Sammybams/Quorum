"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState, use } from "react";

import BrandWordmark from "@/components/brand-wordmark";
import CodeStep from "@/components/code-step";
import { apiGet, apiPost } from "@/lib/api";
import { saveSession } from "@/lib/session";
import { needsCode, type SignInResult } from "@/lib/two-step";

type InvitePreview = {
  workspace_name: string;
  workspace_slug: string;
  email?: string;
  role_name: string;
  expires_at?: string;
};

export default function InviteAcceptPage(props: { params: Promise<{ token: string }> }) {
  const params = use(props.params);
  const router = useRouter();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [fullName, setFullName] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [codeNeeded, setCodeNeeded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        setPreview(await apiGet<InvitePreview>(`/invites/${params.token}`));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Invitation not found.");
      } finally {
        setLoading(false);
      }
    }

    load();
  }, [params.token]);

  function acceptInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    accept();
  }

  async function accept(code?: string) {
    setSubmitting(true);
    setError(null);
    try {
      const session = await apiPost<
        SignInResult,
        { full_name: string; phone_number?: string; password: string; code?: string }
      >(`/invites/${params.token}/accept`, {
        full_name: fullName.trim(),
        phone_number: phoneNumber.trim() || undefined,
        password,
        code,
      });
      if (needsCode(session)) {
        setCodeNeeded(true);
        return;
      }
      saveSession(session);
      router.push(`/${session.workspace_slug}/dashboard`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to accept invitation.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="signup-screen">
      <header className="signup-top">
        <Link className="wordmark" href="/">
          <BrandWordmark />
        </Link>
        <Link href="/login" className="subtle-link">
          Sign in
        </Link>
      </header>

      <section className="signup-grid">
        <aside className="signup-copy">
          <p className="eyebrow">Invitation</p>
          <h1>{loading ? "Loading invitation..." : "Join your workspace."}</h1>
          <p>
            {preview
              ? `You have been invited to join ${preview.workspace_name} as ${preview.role_name}.`
              : "Accept a workspace invite and create your Quorum account."}
          </p>
        </aside>

        <section className="signup-card">
          {codeNeeded ? (
            <>
              <h2>Enter your code</h2>
              <p>You already have a Quorum account, with two-step sign-in on.</p>
              <CodeStep
                onSubmit={accept}
                onBack={() => {
                  setCodeNeeded(false);
                  setError(null);
                }}
                busy={submitting}
                error={error}
                action="Join workspace"
              />
            </>
          ) : (
            <>
              <h2>Accept invitation</h2>
              {preview ? <p className="portal-preview">{preview.email}</p> : null}
              <form className="form-stack" onSubmit={acceptInvite}>
                <label>
                  Full name
                  <input value={fullName} onChange={(event) => setFullName(event.target.value)} required />
                </label>
                <label>
                  Phone number
                  <input value={phoneNumber} onChange={(event) => setPhoneNumber(event.target.value)} />
                </label>
                <div className="form-two">
                  <label>
                    Password
                    <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required />
                    <small>At least 8 characters. Already have a Quorum account? Enter its current password.</small>
                  </label>
                  <label>
                    Confirm password
                    <input
                      type="password"
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      required
                    />
                  </label>
                </div>
                {error ? <p className="form-error">{error}</p> : null}
                <button className="btn-primary" type="submit" disabled={submitting || loading || !preview}>
                  {submitting ? "Joining..." : "Accept & join workspace"}
                </button>
              </form>
            </>
          )}
        </section>
      </section>
    </main>
  );
}
