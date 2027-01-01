"use client";

import Link from "next/link";
import { FormEvent, Suspense, useEffect, useRef, useState, use } from "react";
import { useSearchParams } from "next/navigation";

import GoogleButton, { GoogleMark } from "@/components/google-button";
import { apiDelete, apiGet, apiPost } from "@/lib/api";
import { usePageFailure } from "@/lib/use-page-failure";

type Workspace = { id: number; slug: string; name: string };
type Integration = {
  provider: string;
  status: string;
  configured: boolean;
  connected_email?: string | null;
  scopes: string[];
  connected_at?: string | null;
  expires_at?: string | null;
  metadata: Record<string, string>;
};

type AIUsage = { used: number; limit: number; remaining: number; resets_on: string };
type AIStatus = {
  available: boolean;
  usage?: AIUsage;
  credits_per_job?: number;
  needs_owner_verification?: boolean;
  is_owner?: boolean;
};

function resetDate(value: string) {
  return new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "long", timeZone: "UTC" });
}

const AI_CAPABILITIES = [
  { icon: "edit_note", text: "Draft minutes and action items from a meeting transcript" },
  { icon: "analytics", text: "Write the summary and recommendations in audit reports" },
];

const GOOGLE_CAPABILITIES = [
  { icon: "calendar_month", text: "Schedule meetings on Google Calendar and invite members" },
  { icon: "videocam", text: "Create a Google Meet link for every meeting" },
  { icon: "description", text: "Pull Meet transcripts in after the call" },
  { icon: "mail", text: "Email people from this Gmail when whoever is acting hasn't connected their own" },
];

const FIREFLIES_CAPABILITIES = [
  { icon: "graphic_eq", text: "Import transcripts from your own Fireflies account" },
  { icon: "auto_awesome", text: "Turn them into minutes and action items" },
  { icon: "event_available", text: "Add the Fireflies notetaker when you schedule a meeting" },
];

function formatDate(value?: string | null) {
  if (!value) return null;
  const date = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function CapabilityList({ items }: { items: { icon: string; text: string }[] }) {
  return (
    <ul className="integration-capabilities">
      {items.map((item) => (
        <li key={item.text}>
          <span className="material-symbols-outlined" aria-hidden="true">
            {item.icon}
          </span>
          {item.text}
        </li>
      ))}
    </ul>
  );
}

function ConnectedAccount({ email, since }: { email?: string | null; since?: string | null }) {
  return (
    <div className="integration-account">
      <span className="integration-account-avatar" aria-hidden="true">
        {(email || "?").slice(0, 1).toUpperCase()}
      </span>
      <span>
        <strong>{email || "Connected account"}</strong>
        {formatDate(since) ? <small>Connected {formatDate(since)}</small> : null}
      </span>
    </div>
  );
}

function IntegrationsPageContent({ params }: { params: { workspaceSlug: string } }) {
  const searchParams = useSearchParams();
  const failPage = usePageFailure();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [google, setGoogle] = useState<Integration | null>(null);
  const [fireflies, setFireflies] = useState<Integration | null>(null);
  const [error, setError] = useState<string | null>(searchParams.get("status") === "error" ? searchParams.get("message") : null);
  const [notice, setNotice] = useState<string | null>(null);
  const finishing = useRef(false); // the code works once, and effects run twice in development
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [firefliesKey, setFirefliesKey] = useState("");
  const [ai, setAi] = useState<AIStatus | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        // Back from Google: finish as the signed-in person, and take the one-time code out of the address first.
        const code = searchParams.get("google_code");
        const state = searchParams.get("google_state");
        if (code && state && !finishing.current) {
          finishing.current = true;
          window.history.replaceState(null, "", window.location.pathname);
          try {
            await apiPost(`/workspaces/${found.id}/integrations/google/complete`, { code, state });
            setNotice("Google is connected. Meetings can now be scheduled on your calendar.");
          } catch (err) {
            setError(err instanceof Error ? err.message : "Unable to connect Google.");
          }
        }
        const integrations = await apiGet<Integration[]>(`/workspaces/${found.id}/integrations`);
        setGoogle(integrations.find((item) => item.provider === "google_workspace") || null);
        setFireflies(integrations.find((item) => item.provider === "fireflies") || null);
        // Read-only: the AI setup lives in server settings, so a failure here shouldn't block the page.
        apiGet<AIStatus>(`/workspaces/${found.id}/integrations/ai`)
          .then(setAi)
          .catch(() => setAi({ available: false }));
      } catch (err) {
        failPage(err);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [params.workspaceSlug, failPage]);

  const googleConnected = google?.status === "connected";
  const googleNeedsReconnect =
    googleConnected && (google?.metadata?.calendar !== "available" || google?.metadata?.gmail !== "available");
  const firefliesConnected = fireflies?.status === "connected";

  async function resendVerification() {
    setBusy("verify");
    setError(null);
    try {
      const result = await apiPost<{ message: string }, Record<string, never>>("/auth/resend-verification", {});
      setNotice(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to send the link.");
    } finally {
      setBusy(null);
    }
  }

  async function connectGoogle() {
    if (!workspace) return;
    setBusy("google");
    setError(null);
    try {
      const result = await apiPost<{ authorization_url: string }, Record<string, never>>(
        `/workspaces/${workspace.id}/integrations/google/oauth/start`,
        {},
      );
      window.location.href = result.authorization_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start the Google connection.");
      setBusy(null);
    }
  }

  async function disconnectGoogle() {
    if (!workspace || !window.confirm("Disconnect Google? New meetings won't be added to Google Calendar.")) return;
    setBusy("google");
    setError(null);
    try {
      await apiDelete(`/workspaces/${workspace.id}/integrations/google`);
      setGoogle((current) => (current ? { ...current, status: "not_connected", connected_email: null, connected_at: null } : current));
      setNotice("Google disconnected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to disconnect Google.");
    } finally {
      setBusy(null);
    }
  }

  async function connectFireflies(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace) return;
    setBusy("fireflies");
    setError(null);
    try {
      const result = await apiPost<Integration, { api_key: string }>(`/workspaces/${workspace.id}/integrations/fireflies`, {
        api_key: firefliesKey.trim(),
      });
      setFireflies(result);
      setFirefliesKey("");
      setNotice("Fireflies is connected. You can now import transcripts from any meeting page.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to connect Fireflies.");
    } finally {
      setBusy(null);
    }
  }

  async function disconnectFireflies() {
    if (!workspace || !window.confirm("Disconnect Fireflies from this workspace?")) return;
    setBusy("fireflies");
    setError(null);
    try {
      await apiDelete(`/workspaces/${workspace.id}/integrations/fireflies`);
      setFireflies((current) => (current ? { ...current, status: "not_connected", connected_email: null, connected_at: null } : current));
      setNotice("Fireflies disconnected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to disconnect Fireflies.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="page-stack integrations-page">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Settings</p>
          <h1>Integrations</h1>
          <p>Connect the tools your exco already uses. Each workspace connects its own accounts.</p>
        </div>
        <Link href={`/${params.workspaceSlug}/settings/workspace`} className="btn-ghost">
          Workspace settings
        </Link>
      </header>

      {notice ? <p className="status-note">{notice}</p> : null}
      {error ? <p className="form-error">{error}</p> : null}

      <article className="integration-card">
        <div className="integration-head">
          <span className="integration-logo integration-logo-google">
            <GoogleMark size={26} />
          </span>
          <div className="integration-title">
            <h2>Google Workspace</h2>
            <p>Calendar, Meet, Docs and Gmail</p>
          </div>
          <span className={`integration-status ${googleConnected ? "is-connected" : ""}`}>
            {loading ? "Checking…" : googleConnected ? "Connected" : "Not connected"}
          </span>
        </div>

        <CapabilityList items={GOOGLE_CAPABILITIES} />

        {googleNeedsReconnect ? (
          <p className="integration-callout">
            <span className="material-symbols-outlined" aria-hidden="true">
              info
            </span>
            Reconnect once to allow calendar scheduling and sending email. Your existing data stays as it is.
          </p>
        ) : null}

        <div className="integration-foot">
          {googleConnected ? (
            <ConnectedAccount email={google?.connected_email} since={google?.connected_at} />
          ) : (
            <p className="integration-hint">Sign in with the Google account that should own your meeting invites.</p>
          )}
          <div className="integration-actions">
            {google && !google.configured ? (
              <p className="integration-hint">Google sign-in isn&apos;t available on this Quorum server yet.</p>
            ) : googleConnected ? (
              <>
                {googleNeedsReconnect ? (
                  <GoogleButton label="Reconnect Google" onClick={connectGoogle} disabled={busy === "google"} />
                ) : null}
                <button type="button" className="btn-ghost" onClick={disconnectGoogle} disabled={busy === "google"}>
                  Disconnect
                </button>
              </>
            ) : (
              <GoogleButton
                label={busy === "google" ? "Opening Google…" : "Continue with Google"}
                onClick={connectGoogle}
                disabled={loading || busy === "google"}
              />
            )}
          </div>
        </div>
      </article>

      <article className="integration-card">
        <div className="integration-head">
          <span className="integration-logo integration-logo-fireflies">
            <span className="material-symbols-outlined" aria-hidden="true">
              graphic_eq
            </span>
          </span>
          <div className="integration-title">
            <h2>Fireflies.ai</h2>
            <p>Meeting recorder and transcripts</p>
          </div>
          <span className={`integration-status ${firefliesConnected ? "is-connected" : ""}`}>
            {loading ? "Checking…" : firefliesConnected ? "Connected" : "Not connected"}
          </span>
        </div>

        <CapabilityList items={FIREFLIES_CAPABILITIES} />

        {firefliesConnected ? (
          <div className="integration-foot">
            <ConnectedAccount email={fireflies?.connected_email} since={fireflies?.connected_at} />
            <div className="integration-actions">
              <button type="button" className="btn-ghost" onClick={disconnectFireflies} disabled={busy === "fireflies"}>
                Disconnect
              </button>
            </div>
          </div>
        ) : (
          <form className="integration-key-form" onSubmit={connectFireflies}>
            <label htmlFor="fireflies-key">Your Fireflies API key</label>
            <div className="integration-key-row">
              <input
                id="fireflies-key"
                type="password"
                autoComplete="off"
                placeholder="Paste your API key"
                value={firefliesKey}
                onChange={(event) => setFirefliesKey(event.target.value)}
                required
                minLength={8}
              />
              <button type="submit" className="btn-primary" disabled={busy === "fireflies" || loading}>
                {busy === "fireflies" ? "Checking…" : "Connect"}
              </button>
            </div>
            <p className="integration-hint">
              In Fireflies, open{" "}
              <a href="https://app.fireflies.ai/settings" target="_blank" rel="noreferrer">
                Settings → Developer settings
              </a>{" "}
              and copy your API key. It&apos;s stored encrypted and only used to read this workspace&apos;s transcripts.
            </p>
          </form>
        )}
      </article>

      <article className="integration-card">
        <div className="integration-head">
          <span className="integration-logo integration-logo-ai">
            <span className="material-symbols-outlined" aria-hidden="true">
              auto_awesome
            </span>
          </span>
          <div className="integration-title">
            <h2>AI assistance</h2>
            <p>Built into Quorum, nothing to connect</p>
          </div>
          <span className={`integration-status ${ai?.available ? "is-connected" : ""}`}>
            {ai ? (ai.available ? "On" : "Unavailable") : "Checking…"}
          </span>
        </div>

        <CapabilityList items={AI_CAPABILITIES} />

        {ai && !ai.available ? (
          <p className="integration-hint">
            AI drafting isn&apos;t available right now. Transcripts are kept as drafts you can edit, and reports use Quorum&apos;s
            standard template.
          </p>
        ) : null}

        {ai?.available && ai.needs_owner_verification ? (
          <div className="integration-hint">
            <p>
              {ai.is_owner
                ? "Verify your email to start using AI drafts."
                : "AI drafts turn on once the workspace owner verifies their email."}
            </p>
            {ai.is_owner ? (
              <button type="button" className="btn-secondary" onClick={resendVerification} disabled={busy === "verify"}>
                {busy === "verify" ? "Sending…" : "Send verification link"}
              </button>
            ) : null}
          </div>
        ) : null}

        {ai?.available && ai.usage ? (
          <div className="ai-usage">
            <div className="ai-usage-row">
              <span>AI credits this month</span>
              <strong>
                {ai.usage.used} of {ai.usage.limit}
              </strong>
            </div>
            <div
              className="ai-usage-bar"
              role="progressbar"
              aria-label="AI credits used this month"
              aria-valuemin={0}
              aria-valuemax={ai.usage.limit}
              aria-valuenow={Math.min(ai.usage.used, ai.usage.limit)}
            >
              <span
                className={ai.usage.remaining === 0 ? "is-full" : ""}
                style={{ width: `${ai.usage.limit ? Math.min(100, (ai.usage.used / ai.usage.limit) * 100) : 100}%` }}
              />
            </div>
            <p className="integration-hint">
              {ai.usage.remaining < (ai.credits_per_job ?? 10)
                ? `Not enough left for another draft. Minutes stay as editable drafts and reports use the standard template until ${resetDate(ai.usage.resets_on)}.`
                : `Each AI-written set of minutes or report uses ${ai.credits_per_job ?? 10} credits. Resets on ${resetDate(ai.usage.resets_on)}.`}
            </p>
          </div>
        ) : null}
      </article>
    </section>
  );
}

export default function IntegrationsPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  return (
    <Suspense fallback={<section className="page-stack integrations-page" />}>
      <IntegrationsPageContent params={params} />
    </Suspense>
  );
}
