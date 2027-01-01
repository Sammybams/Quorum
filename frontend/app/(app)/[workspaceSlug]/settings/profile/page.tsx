"use client";

import Link from "next/link";
import { FormEvent, use, useEffect, useState } from "react";

import { SkeletonLines } from "@/components/skeleton";
import { apiGet, apiPatch } from "@/lib/api";
import { SESSION_CHANGED, initialsOf, readSession, saveSession } from "@/lib/session";
import { useTwoStep } from "@/lib/two-step";
import { usePageFailure } from "@/lib/use-page-failure";

type Me = { full_name: string; email: string; phone: string | null; email_verified: boolean; created_at: string };
type Membership = { workspace_slug: string; workspace_name: string; role: string };

export default function ProfilePage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const failPage = usePageFailure();
  const { status: twoStep } = useTwoStep();
  const [me, setMe] = useState<Me | null>(null);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    apiGet<{ user: Me; workspaces: Membership[] }>("/auth/me")
      .then(({ user, workspaces }) => {
        setMe(user);
        setMemberships(workspaces);
        setName(user.full_name);
        setPhone(user.phone || "");
      })
      .catch(failPage);
  }, [failPage]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await apiPatch<Me, { full_name: string; phone: string | null }>("/auth/me", { full_name: name, phone: phone.trim() || null });
      setMe(saved);
      setName(saved.full_name);
      setPhone(saved.phone || "");
      const session = readSession();
      if (session) saveSession({ ...session, member_name: saved.full_name });
      window.dispatchEvent(new Event(SESSION_CHANGED));
      setNotice("Saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "We couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const demo = twoStep?.available === false;
  const here = memberships.find((item) => item.workspace_slug === params.workspaceSlug);
  const unchanged = me !== null && name.trim() === me.full_name && phone.trim() === (me.phone || "");

  return (
    <section className="page-stack account-page">
      <header className="page-head">
        <p className="eyebrow">Your account</p>
        <h1>Your profile</h1>
        <p>Your name is what other members of your associations see.</p>
      </header>

      {!me ? (
        <article className="panel-card">
          <SkeletonLines />
        </article>
      ) : (
        <>
          <article className="panel-card profile-hero">
            <span className="profile-avatar" aria-hidden="true">
              {initialsOf(me.full_name)}
            </span>
            <div>
              <h2>{me.full_name}</h2>
              <p>
                {me.email}
                {" · "}On Quorum since {new Date(me.created_at).toLocaleDateString("en-GB", { month: "long", year: "numeric" })}
              </p>
              {here ? <span className="profile-role">{here.role}</span> : null}
            </div>
          </article>

          <article className="panel-card">
            <h2>Your details</h2>
            <form className="form-stack" onSubmit={save}>
              <label>
                Full name
                <input value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" maxLength={120} required disabled={demo} />
              </label>
              <label>
                Phone number (optional)
                <input type="tel" value={phone} onChange={(event) => setPhone(event.target.value)} autoComplete="tel" maxLength={40} disabled={demo} />
              </label>
              {demo ? <p className="muted-copy">Everyone shares this demo account, so its details can&apos;t be changed.</p> : null}
              {error ? (
                <p className="form-error" role="alert">
                  {error}
                </p>
              ) : null}
              {notice ? (
                <p className="status-note" role="status">
                  {notice}
                </p>
              ) : null}
              <div className="form-actions">
                <button type="submit" className="btn-primary" disabled={busy || demo || unchanged}>
                  {busy ? "Saving…" : "Save changes"}
                </button>
              </div>
            </form>
          </article>

          <article className="panel-card">
            <h2>Signing in</h2>
            <ul className="account-rows">
              <li>
                <div>
                  <span className="material-symbols-outlined" aria-hidden="true">mail</span>
                  <span>
                    <strong>Email</strong>
                    <small>{me.email}</small>
                  </span>
                  <span className={`status-pill ${me.email_verified ? "ok" : "pending"}`}>{me.email_verified ? "Confirmed" : "Not confirmed"}</span>
                </div>
              </li>
              {twoStep?.available ? (
                <li>
                  <Link href={`/${params.workspaceSlug}/settings/two-step`}>
                    <span className="material-symbols-outlined" aria-hidden="true">shield_lock</span>
                    <span>
                      <strong>Two-step sign-in</strong>
                      <small>{twoStep.on ? "A code from your phone is needed to sign in." : "Add a code from your phone as a second lock."}</small>
                    </span>
                    <span className={`status-pill ${twoStep.on ? "ok" : "pending"}`}>{twoStep.on ? "On" : "Off"}</span>
                  </Link>
                </li>
              ) : null}
            </ul>
          </article>

          <article className="panel-card">
            <h2>Your associations</h2>
            <ul className="account-rows">
              {memberships.map((item) => (
                <li key={item.workspace_slug}>
                  <div>
                    <span className="material-symbols-outlined" aria-hidden="true">groups</span>
                    <span>
                      <strong>{item.workspace_name}</strong>
                      <small>{item.role}</small>
                    </span>
                    {item.workspace_slug === params.workspaceSlug ? <span className="status-pill plain">Open now</span> : null}
                  </div>
                </li>
              ))}
            </ul>
          </article>
        </>
      )}
    </section>
  );
}
