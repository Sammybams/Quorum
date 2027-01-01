"use client";

import { use, useEffect, useRef, useState } from "react";

import GoogleButton, { GoogleMark } from "@/components/google-button";
import { SkeletonLines } from "@/components/skeleton";
import { apiDelete, apiGet, apiPost } from "@/lib/api";
import type { MeetingTools } from "@/lib/meeting";
import { usePageFailure } from "@/lib/use-page-failure";

/** Connect your own Google account, so what you do in Quorum goes out as you. */
export default function MyGooglePage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const failPage = usePageFailure();
  const [workspaceId, setWorkspaceId] = useState<number | null>(null);
  const [tools, setTools] = useState<MeetingTools | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const finishing = useRef(false); // Google's code works once, and effects run twice in development

  useEffect(() => {
    async function load() {
      const query = new URLSearchParams(window.location.search);
      const code = query.get("google_code");
      const state = query.get("google_state");
      if (code || query.get("status")) window.history.replaceState(null, "", window.location.pathname);
      try {
        const workspace = await apiGet<{ id: number }>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspaceId(workspace.id);
        if (query.get("status") === "error") setError("Google wasn't connected. You can try again whenever you like.");
        if (code && state && !finishing.current) {
          finishing.current = true;
          try {
            const done = await apiPost<{ message: string }, { code: string; state: string }>(`/workspaces/${workspace.id}/integrations/google/mine/complete`, { code, state });
            setNotice(done.message);
          } catch (err) {
            setError(err instanceof Error ? err.message : "Unable to connect Google.");
          }
        } else if (code) {
          return; // the first run is finishing it
        }
        setTools(await apiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`));
      } catch (err) {
        failPage(err);
      }
    }
    load();
  }, [params.workspaceSlug, failPage]);

  async function connect() {
    setBusy(true);
    setError(null);
    try {
      const result = await apiPost<{ authorization_url: string }, { back: "settings" }>(`/workspaces/${workspaceId}/integrations/google/mine/start`, { back: "settings" });
      window.location.href = result.authorization_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to open Google.");
      setBusy(false);
    }
  }

  async function disconnect() {
    if (!window.confirm("Disconnect your Google account? Your messages stop coming from you, and Quorum can't change meetings already on your calendar.")) return;
    setBusy(true);
    setError(null);
    try {
      await apiDelete(`/workspaces/${workspaceId}/integrations/google/mine`);
      setTools(await apiGet<MeetingTools>(`/workspaces/${workspaceId}/integrations/status`));
      setNotice("Your Google account is disconnected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to disconnect Google.");
    } finally {
      setBusy(false);
    }
  }

  const connected = Boolean(tools?.my_google_email || tools?.my_google_calendar);
  const fallback = !tools
    ? ""
    : tools.is_demo
      ? "The demo doesn't send emails or connect accounts. In your own workspace, connect your Google account here."
      : tools.email_from
        ? `Until then, your messages go out from ${tools.email_from}, with your name on them.`
        : tools.email_invites
          ? "Until then, your messages go out from Quorum's own address."
          : "Until then, people see your messages in Quorum but nobody is emailed.";

  return (
    <section className="page-stack integrations-page">
      <header className="page-head">
        <h1>Your Google account</h1>
        <p>Connect it, and what you send in Quorum comes from you.</p>
      </header>
      {notice ? <p className="status-note">{notice}</p> : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      <article className="integration-card">
        <div className="integration-head">
          <span className="integration-logo integration-logo-google">
            <GoogleMark size={26} />
          </span>
          <div className="integration-title">
            <h2>Google</h2>
            <p>{tools?.my_google_email || "Gmail, Calendar and Meet"}</p>
          </div>
          <span className={`integration-status ${connected ? "is-connected" : ""}`}>{!tools ? "Checking…" : connected ? "Connected" : "Not connected"}</span>
        </div>
        {!tools ? (
          error ? null : <SkeletonLines />
        ) : (
          <>
            <ul className="integration-capabilities">
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">
                  outgoing_mail
                </span>
                Tasks you give, announcements, invitations and meeting notices are emailed from your Gmail
              </li>
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">
                  calendar_month
                </span>
                Meetings you schedule go on your calendar, with a Meet link
              </li>
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">
                  lock
                </span>
                Quorum can&apos;t read your inbox, and only sends when you do something here
              </li>
            </ul>
            {connected && !tools.my_google_gmail ? (
              <p className="integration-callout">
                <span className="material-symbols-outlined" aria-hidden="true">
                  info
                </span>
                Your account can schedule meetings but not send email yet. Connect again and tick the email box.
              </p>
            ) : null}
            <div className="integration-foot">
              <p className="integration-hint">{connected ? "Only you use this account. It's forgotten if you leave the workspace." : fallback}</p>
              <div className="integration-actions">
                {tools.can_connect_google && !(connected && tools.my_google_gmail) ? (
                  <GoogleButton label={busy ? "One moment…" : connected ? "Connect again" : "Connect my Google"} onClick={connect} disabled={busy} />
                ) : null}
                {connected ? (
                  <button type="button" className="btn-ghost" onClick={disconnect} disabled={busy}>
                    Disconnect
                  </button>
                ) : null}
                {!connected && !tools.can_connect_google && !tools.is_demo ? <p className="integration-hint">Google sign-in isn&apos;t available yet.</p> : null}
              </div>
            </div>
          </>
        )}
      </article>
    </section>
  );
}
