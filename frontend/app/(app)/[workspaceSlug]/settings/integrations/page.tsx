"use client";

import Link from "next/link";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import GoogleButton, { GoogleMark } from "@/components/google-button";
import { apiDelete, apiGet, apiPost } from "@/lib/api";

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

type AIStep = {
  role: "main" | "backup";
  provider: string;
  provider_label: string;
  model: string | null;
  ready: boolean;
  problem: string | null;
};
type AIStatus = { configured: boolean; tasks: Record<string, AIStep[]> };

const AI_TASK_LABELS: Record<string, string> = {
  meeting_minutes: "Meeting minutes",
  report_narrative: "Audit reports",
};

const GOOGLE_CAPABILITIES = [
  { icon: "calendar_month", text: "Schedule meetings on Google Calendar and invite members" },
  { icon: "videocam", text: "Create a Google Meet link for every meeting" },
  { icon: "description", text: "Pull Meet transcripts in after the call" },
  { icon: "mail", text: "Send member invitations from your Gmail" },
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
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [google, setGoogle] = useState<Integration | null>(null);
  const [fireflies, setFireflies] = useState<Integration | null>(null);
  const [error, setError] = useState<string | null>(searchParams.get("status") === "error" ? searchParams.get("message") : null);
  const [notice, setNotice] = useState<string | null>(
    searchParams.get("status") === "connected" ? "Google is connected. Meetings can now be scheduled on your calendar." : null,
  );
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [firefliesKey, setFirefliesKey] = useState("");
  const [ai, setAi] = useState<AIStatus | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        const integrations = await apiGet<Integration[]>(`/workspaces/${found.id}/integrations`);
        setGoogle(integrations.find((item) => item.provider === "google_workspace") || null);
        setFireflies(integrations.find((item) => item.provider === "fireflies") || null);
        // Read-only: the AI setup lives in server settings, so a failure here shouldn't block the page.
        apiGet<AIStatus>(`/workspaces/${found.id}/integrations/ai`)
          .then(setAi)
          .catch(() => setAi(null));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load integrations.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [params.workspaceSlug]);

  const googleConnected = google?.status === "connected";
  const googleNeedsReconnect =
    googleConnected && (google?.metadata?.calendar !== "available" || google?.metadata?.gmail !== "available");
  const firefliesConnected = fireflies?.status === "connected";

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
            Reconnect once to allow calendar scheduling and Gmail invitations. Your existing data stays as it is.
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
            <h2>AI provider</h2>
            <p>Drafts meeting minutes and writes audit reports</p>
          </div>
          <span className={`integration-status ${ai?.configured ? "is-connected" : ""}`}>
            {loading || (!ai && !error) ? "Checking…" : ai?.configured ? "Ready" : "Not set up"}
          </span>
        </div>

        {ai ? (
          <div className="ai-routes">
            {Object.entries(ai.tasks).map(([task, steps]) => (
              <div key={task} className="ai-route">
                <strong>{AI_TASK_LABELS[task] || task}</strong>
                <ol>
                  {steps.map((step, index) => (
                    <li key={`${step.provider}-${step.model}-${index}`} className={step.ready ? "" : "is-off"}>
                      <span className="ai-route-role">{step.role === "main" ? "Main" : "Backup"}</span>
                      <span className="ai-route-name">
                        {step.provider_label}
                        {step.model ? <code>{step.model}</code> : null}
                      </span>
                      <span className="ai-route-state">{step.ready ? "Ready" : step.problem}</span>
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        ) : null}

        <p className="integration-hint">
          Quorum works with Anthropic (Claude), OpenAI, xAI (Grok) or any OpenAI-compatible service. The server admin picks them
          with <code>AI_PROVIDER</code>, <code>AI_MODEL</code> and <code>AI_FALLBACKS</code>; if the main provider fails (for
          example, it runs out of credits), the backups are tried in order. Without any provider, transcripts are kept as
          drafts you can edit, and reports use Quorum&apos;s standard template.
        </p>
      </article>
    </section>
  );
}

export default function IntegrationsPage({ params }: { params: { workspaceSlug: string } }) {
  return (
    <Suspense fallback={<section className="page-stack integrations-page" />}>
      <IntegrationsPageContent params={params} />
    </Suspense>
  );
}
