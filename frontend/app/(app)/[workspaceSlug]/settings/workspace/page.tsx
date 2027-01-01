"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAppHost } from "@/lib/use-app-host";
import { FormEvent, useEffect, useState, use } from "react";

import CodeField from "@/components/code-field";
import VerificationCard from "@/components/verification-card";
import VerifiedBadge from "@/components/verified-badge";
import WebAddressField from "@/components/web-address-field";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import type { Page } from "@/lib/paging";
import { renameWorkspace } from "@/lib/session";
import { slugify } from "@/lib/slugify";
import { useTwoStep } from "@/lib/two-step";
import { usePageFailure } from "@/lib/use-page-failure";

type Workspace = { id: number; name: string; slug: string; description?: string; verified?: boolean };
type Member = { id: number; full_name: string; email?: string | null; role: string };
type Role = { id: number; name: string; key: string };

export default function WorkspaceSettingsPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const appHost = useAppHost();
  const router = useRouter();
  const failPage = usePageFailure();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [members, setMembers] = useState<Member[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [targetMemberId, setTargetMemberId] = useState<number | null>(null);
  const [fallbackRoleId, setFallbackRoleId] = useState<number | null>(null);
  const [confirmPassword, setConfirmPassword] = useState("");
  const [code, setCode] = useState("");
  const { status: twoStep } = useTwoStep();
  const turnOnFirst = twoStep?.required && !twoStep.on;
  const [transferError, setTransferError] = useState<string | null>(null);
  const [transferLoading, setTransferLoading] = useState(false);
  const [transferMessage, setTransferMessage] = useState<string | null>(null);

  // Saving a new address reopens this page there, so the message has to come along.
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("moved")) {
      setSaved(true);
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        setName(found.name);
        setSlug(found.slug);
        setDescription(found.description || "");
        const [loadedMembers, loadedRoles] = await Promise.all([
          apiGet<Page<Member>>(`/workspaces/${found.id}/members?limit=200`).then((page) => page.items),
          apiGet<Role[]>(`/workspaces/${found.id}/roles`),
        ]);
        setMembers(loadedMembers);
        setRoles(loadedRoles);
        setTargetMemberId(loadedMembers[0]?.id || null);
        const fallback = loadedRoles.find((role) => role.key === "secretary") || loadedRoles.find((role) => role.key === "core_member") || loadedRoles[0] || null;
        setFallbackRoleId(fallback?.id || null);
      } catch (err) {
        failPage(err);
      } finally {
        setLoading(false);
      }
    }

    load();
  }, [params.workspaceSlug, failPage]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace) {
      return;
    }

    setSaving(true);
    setSaved(false);
    setError(null);
    try {
      const updated = await apiPatch<Workspace, { name: string; slug: string; description?: string }>(
        `/workspaces/${workspace.id}`,
        {
          name,
          slug: slugify(slug),
          description,
        },
      );
      setWorkspace(updated);
      setName(updated.name);
      setSlug(updated.slug);
      setDescription(updated.description || "");
      setSaved(true);
      renameWorkspace(params.workspaceSlug, updated);
      if (updated.slug !== params.workspaceSlug) {
        router.replace(`/${updated.slug}/settings/workspace?moved=1`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save workspace.");
    } finally {
      setSaving(false);
    }
  }

  async function transferOwnership(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !targetMemberId) {
      return;
    }
    setTransferLoading(true);
    setTransferMessage(null);
    setTransferError(null);
    try {
      const response = await apiPost<{ message: string }, { target_member_id: number; password: string; code?: string; fallback_role_id?: number }>(
        `/workspaces/${workspace.id}/transfer-ownership`,
        {
          target_member_id: targetMemberId,
          password: confirmPassword,
          code: code || undefined,
          fallback_role_id: fallbackRoleId || undefined,
        },
      );
      setTransferMessage(response.message);
      setConfirmPassword("");
      setCode("");
    } catch (err) {
      setTransferError(err instanceof Error ? err.message : "Unable to transfer ownership.");
    } finally {
      setTransferLoading(false);
    }
  }

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Settings</p>
          <h1>Workspace settings</h1>
          <p>Manage your association's name, web address and public page.</p>
        </div>
        <div className="page-actions">
          <Link href={`/${params.workspaceSlug}/settings/payouts`} className="btn-secondary">
            Online payments
          </Link>
          <Link href={`/${params.workspaceSlug}/settings/integrations`} className="btn-secondary">
            Integrations
          </Link>
          <Link href={`/${params.workspaceSlug}/settings/roles`} className="btn-secondary">
            Roles & permissions
          </Link>
        </div>
      </header>

      <section className="content-grid">
        <article className="panel-card">
          <h2>Workspace profile</h2>
          <form className="form-stack" onSubmit={save}>
            <label>
              Workspace name
              <input value={name} onChange={(event) => setName(event.target.value)} disabled={!workspace} maxLength={255} required />
            </label>
            <WebAddressField value={slug} onChange={setSlug} current={workspace?.slug} workspaceId={workspace?.id} disabled={!workspace} />
            {workspace && slugify(slug) !== workspace.slug ? (
              <p className="status-note is-info">Links you&apos;ve already shared will keep working, and nobody else can take your old address.</p>
            ) : null}
            {workspace?.verified && (slugify(slug) !== workspace.slug || name.trim() !== workspace.name) ? (
              <p className="status-note is-warning">
                This removes your Verified badge, because it belongs to the name and address we checked. You can ask for it again.
              </p>
            ) : null}
            <label>
              Portal tagline / description
              <textarea rows={4} value={description} onChange={(event) => setDescription(event.target.value)} disabled={!workspace} />
            </label>
            {error ? <p className="form-error">{error}</p> : null}
            {saved ? <p className="status-note">Workspace settings saved.</p> : null}
            <button type="submit" className="btn-primary" disabled={saving || !workspace}>
              {saving ? "Saving..." : "Save settings"}
            </button>
          </form>
        </article>

        <article className="panel-card">
          <p className="eyebrow">Public portal</p>
          <h2>
            {name || "Workspace name"} {workspace ? <VerifiedBadge verified={workspace.verified} address={workspace.slug} /> : null}
          </h2>
          <p>{description || "Your public portal tagline will appear here."}</p>
          <div className="portal-preview">{appHost}/portal/{slug || "workspace"}</div>
        </article>

        {workspace ? <VerificationCard key={`${workspace.name}/${workspace.slug}`} workspaceId={workspace.id} /> : null}

        <article className="panel-card">
          <p className="eyebrow">Ownership</p>
          <h2>Transfer workspace ownership</h2>
          <p>Move the owner role to another active member when leadership changes.</p>
          <form className="form-stack" onSubmit={transferOwnership}>
            <label>
              New owner
              <span className="select-shell">
                <select value={targetMemberId || ""} onChange={(event) => setTargetMemberId(Number(event.target.value))} required>
                  {members.map((member) => (
                    <option key={member.id} value={member.id}>
                      {member.full_name} · {member.role}
                    </option>
                  ))}
                </select>
                <span className="material-symbols-outlined" aria-hidden="true">
                  expand_more
                </span>
              </span>
            </label>
            <label>
              Your fallback role
              <span className="select-shell">
                <select value={fallbackRoleId || ""} onChange={(event) => setFallbackRoleId(Number(event.target.value))}>
                  {roles.map((role) => (
                    <option key={role.id} value={role.id}>
                      {role.name}
                    </option>
                  ))}
                </select>
                <span className="material-symbols-outlined" aria-hidden="true">
                  expand_more
                </span>
              </span>
            </label>
            <label>
              Confirm your password
              <input type="password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required />
            </label>
            {twoStep?.on ? <CodeField value={code} onChange={setCode} /> : null}
            {turnOnFirst ? (
              <p className="status-note is-warning">
                Turn on <Link href={`/${params.workspaceSlug}/settings/two-step`}>two-step sign-in</Link> before you hand over.
              </p>
            ) : null}
            {transferError ? (
              <p className="form-error" role="alert">
                {transferError}
              </p>
            ) : null}
            {transferMessage ? <p className="status-note">{transferMessage}</p> : null}
            <button type="submit" className="btn-primary" disabled={transferLoading || !workspace || turnOnFirst}>
              {transferLoading ? "Transferring..." : "Transfer ownership"}
            </button>
          </form>
        </article>
      </section>
    </section>
  );
}
