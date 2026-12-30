"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useMemo, useState } from "react";

import GrantCode from "@/components/grant-code";
import { GoogleMark } from "@/components/google-button";
import Pager from "@/components/pager";
import { apiDelete, apiDownload, apiGet, apiPost } from "@/lib/api";
import { words } from "@/lib/labels";
import type { Page } from "@/lib/paging";
import { controlsMoney } from "@/lib/two-step";

import ManageMemberDialog, { type ManageAction } from "./manage-member-dialog";

type Workspace = { id: number; slug: string; name: string };
type Member = {
  id: number;
  workspace_id?: number;
  full_name: string;
  level?: string | null;
  email?: string | null;
  role: string;
  role_id: number;
  dues_status?: string;
  // Whether the person signed in may do these to this member.
  can_change_role?: boolean;
  can_remove?: boolean;
};
type Role = { id: number; name: string; key: string; is_system_role: boolean; permissions: string[]; can_assign?: boolean };
type Invitation = {
  id: number;
  email: string;
  role_name: string;
  // Missing when the role can do more than the person signed in, so there is no link to copy.
  token?: string | null;
  status: string;
  email_delivery_status?: string | null;
  email_delivery_provider?: string | null;
  email_delivery_sender?: string | null;
  expires_at?: string | null;
};
// Dues status for the workspace's current (newest) dues cycle.
const DUES_LABEL: Record<string, string> = { paid: "Paid", pending: "Pending", unpaid: "Not paid", none: "No dues yet" };
const DUES_PILL: Record<string, string> = { paid: "ok", pending: "pending" };

type InviteLink = { id: number; token?: string | null; role_name: string; is_active: boolean; expires_at?: string | null };

export default function MembersClient({
  workspace,
  members: membersPage,
  page,
  pageSize,
  query,
}: {
  workspace: Workspace;
  members: Page<Member>;
  page: number;
  pageSize: number;
  query: string;
}) {
  const members = membersPage.items;
  const router = useRouter();
  const [managing, setManaging] = useState<{ member: Member; action: ManageAction } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [inviteVersion, setInviteVersion] = useState(0);
  const canManage = members.some((member) => member.can_change_role || member.can_remove);
  const [exporting, setExporting] = useState(false);
  const [roles, setRoles] = useState<Role[]>([]);
  const [pendingInvitations, setPendingInvitations] = useState<Invitation[]>([]);
  const [pendingTotal, setPendingTotal] = useState(0);
  const [loadingInvitations, setLoadingInvitations] = useState(false);
  const [inviteLinks, setInviteLinks] = useState<InviteLink[]>([]);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [roleId, setRoleId] = useState<number | null>(null);
  const [code, setCode] = useState("");
  const givesControl = controlsMoney(roles.find((item) => item.id === roleId)?.permissions);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [copiedInviteId, setCopiedInviteId] = useState<number | null>(null);

  useEffect(() => {
    async function loadInviteData() {
      try {
        const [loadedRoles, loadedInvitations, loadedInviteLinks] = await Promise.all([
          apiGet<Role[]>(`/workspaces/${workspace.id}/roles`),
          apiGet<Page<Invitation>>(`/workspaces/${workspace.id}/invitations?status=pending`),
          apiGet<InviteLink[]>(`/workspaces/${workspace.id}/invite-links`),
        ]);
        // Only roles this person may give; the server refuses the rest.
        const assignable = loadedRoles.filter((item) => item.can_assign !== false);
        setRoles(assignable);
        setPendingInvitations(loadedInvitations.items);
        setPendingTotal(loadedInvitations.total);
        setInviteLinks(loadedInviteLinks);
        const coreRole = assignable.find((item) => item.key === "core_member") || assignable[0] || null;
        setRoleId(coreRole?.id || null);
      } catch {
        // Role/invite loading requires a logged-in admin token; the page itself can still render read-only.
      }
    }

    loadInviteData();
  }, [workspace.id, inviteVersion]);

  function onManaged(message: string) {
    setManaging(null);
    setNotice(message);
    setInviteVersion((current) => current + 1); // some invitations and links may have been stopped
    router.refresh();
  }

  function manage(member: Member, action: ManageAction) {
    setNotice(null);
    setManaging({ member, action });
  }

  // Invitation emails are sent in the background; check back until each one is sent or failed.
  const sendingIds = pendingInvitations
    .filter((invitation) => invitation.email_delivery_status === "sending")
    .map((invitation) => invitation.id)
    .join(",");
  useEffect(() => {
    if (!sendingIds) {
      return;
    }
    let cancelled = false;
    let attempts = 0;
    let timer: number | undefined;
    async function check() {
      attempts += 1;
      const ids = sendingIds.split(",").map(Number);
      const latest = await Promise.all(
        ids.map((id) => apiGet<Invitation>(`/workspaces/${workspace.id}/invitations/${id}`).catch(() => null)),
      );
      if (cancelled) {
        return;
      }
      const byId = new Map(latest.filter((item): item is Invitation => item !== null).map((item) => [item.id, item]));
      setPendingInvitations((current) => current.map((item) => {
        const updated = byId.get(item.id);
        // Some links are only sent once, when the invitation is made.
        return updated ? { ...updated, token: updated.token ?? item.token } : item;
      }));
      // The effect re-runs when the set of sending ids changes; keep checking (for about a minute) while it doesn't.
      if (attempts < 30 && latest.some((item) => item?.email_delivery_status === "sending")) {
        timer = window.setTimeout(check, 2000);
      }
    }
    timer = window.setTimeout(check, 1500);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sendingIds, workspace.id]);

  const activeLinks = useMemo(
    () => inviteLinks.filter((link) => link.is_active && (!link.expires_at || new Date(`${link.expires_at.replace(/Z$/, "")}Z`) > new Date())),
    [inviteLinks],
  );
  const inviteUrl = useMemo(() => {
    const token = activeLinks.find((link) => link.token)?.token;
    if (!token) {
      return null;
    }
    if (typeof window === "undefined") {
      return `/join/${token}`;
    }
    return `${window.location.origin}/join/${token}`;
  }, [activeLinks]);

  async function turnOffLink(link: InviteLink) {
    setError(null);
    try {
      await apiDelete(`/workspaces/${workspace.id}/invite-links/${link.id}`);
      setInviteLinks((current) => current.map((item) => (item.id === link.id ? { ...item, is_active: false } : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to turn off the link.");
    }
  }

  async function copyInviteLink() {
    if (!inviteUrl) {
      setError("Generate a bulk invite link before copying.");
      return;
    }
    await navigator.clipboard.writeText(inviteUrl);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  }

  async function loadMoreInvitations() {
    setLoadingInvitations(true);
    try {
      const more = await apiGet<Page<Invitation>>(
        `/workspaces/${workspace.id}/invitations?status=pending&offset=${pendingInvitations.length}`,
      );
      setPendingInvitations((current) => {
        const seen = new Set(current.map((item) => item.id));
        return [...current, ...more.items.filter((item) => !seen.has(item.id))];
      });
      setPendingTotal(more.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load more invitations.");
    } finally {
      setLoadingInvitations(false);
    }
  }

  function directInviteUrl(invitation: Invitation) {
    if (typeof window === "undefined") {
      return `/invites/${invitation.token}`;
    }
    return `${window.location.origin}/invites/${invitation.token}`;
  }

  async function copyDirectInvite(invitation: Invitation) {
    await navigator.clipboard.writeText(directInviteUrl(invitation));
    setCopiedInviteId(invitation.id);
    window.setTimeout(() => setCopiedInviteId(null), 1800);
  }

  async function createInviteLink() {
    if (!roleId) {
      setError("Select a role before creating an invite link.");
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const link = await apiPost<InviteLink, { role_id: number; code?: string }>(`/workspaces/${workspace.id}/invite-links`, {
        role_id: roleId,
        code: (givesControl && code) || undefined,
      });
      setCode("");
      setInviteLinks((current) => [link, ...current]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create invite link.");
    } finally {
      setLoading(false);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!roleId) {
      setError("Select a role before sending an invitation.");
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const invitation = await apiPost<Invitation, { email: string; role_id: number; note?: string; code?: string }>(
        `/workspaces/${workspace.id}/invitations`,
        {
          email: email.trim().toLowerCase(),
          role_id: roleId,
          note: note.trim() || undefined,
          code: (givesControl && code) || undefined,
        },
      );

      setPendingInvitations((current) => [invitation, ...current]);
      setPendingTotal((current) => current + 1);
      setEmail("");
      setNote("");
      setCode("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to send invitation.");
    } finally {
      setLoading(false);
    }
  }

  async function exportCsv() {
    // The whole registry, not just this page.
    setExporting(true);
    setError(null);
    try {
      await apiDownload(`/workspaces/${workspace.id}/members/export`, `${workspace.slug}-members.csv`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to export members.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Members</p>
          <h1>Member registry</h1>
          <p>
            {query
              ? `${membersPage.total} ${membersPage.total === 1 ? "member matches" : "members match"} “${query}”`
              : `${membersPage.total} registered ${membersPage.total === 1 ? "member" : "members"}`}
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn-secondary" onClick={() => setInviteOpen(true)}>
            <span className="material-symbols-outlined" aria-hidden="true">
              person_add
            </span>
            Invite
          </button>
          <button type="button" className="btn-ghost" onClick={exportCsv} disabled={exporting || (membersPage.total === 0 && !query)}>
            <span className="material-symbols-outlined" aria-hidden="true">
              download
            </span>
            {exporting ? "Exporting…" : "Export CSV"}
          </button>
        </div>
      </header>

      {pendingInvitations.length > 0 ? (
        <section className="panel-card pending-invites-card">
          <div className="card-head compact">
            <div>
              <h2>Pending invitations</h2>
              <p>{pendingTotal} {pendingTotal === 1 ? "person has" : "people have"} not accepted yet.</p>
            </div>
            <button type="button" className="btn-secondary" onClick={() => setInviteOpen(true)}>
              Manage invites
            </button>
          </div>
          <div className="pending-invite-list">
            {pendingInvitations.map((invitation) => (
              <div className="pending-invite-row" key={invitation.id}>
                <div>
                  <strong>{invitation.email}</strong>
                  <span>
                    {invitation.role_name} · {deliveryLabel(invitation)}
                    {invitation.expires_at ? ` · expires ${new Date(invitation.expires_at).toLocaleDateString()}` : ""}
                  </span>
                </div>
                <span className={`status-pill ${DELIVERY_PILL[invitation.email_delivery_status || ""] || "pending"}`}>
                  {words(invitation.status)}
                </span>
                {invitation.token ? (
                  <button type="button" className="btn-secondary" onClick={() => copyDirectInvite(invitation)}>
                    {copiedInviteId === invitation.id ? "Copied" : "Copy invite link"}
                  </button>
                ) : null}
              </div>
            ))}
            {pendingInvitations.length < pendingTotal ? (
              <div className="event-guest-more">
                <span className="muted-copy">
                  Showing {pendingInvitations.length} of {pendingTotal}
                </span>
                <button type="button" className="btn-secondary" onClick={loadMoreInvitations} disabled={loadingInvitations}>
                  {loadingInvitations ? "Loading…" : "Load more"}
                </button>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      {notice ? (
        <p className="form-success" role="status">
          {notice}
        </p>
      ) : null}
      {error && !inviteOpen ? <p className="form-error">{error}</p> : null}

      <section className="panel-card">
        {membersPage.total > 0 || query ? (
          <form className="list-search" role="search" action={`/${workspace.slug}/members`}>
            <input type="search" name="q" defaultValue={query} placeholder="Search by name or email" aria-label="Search members" />
            <button type="submit" className="btn-secondary">
              Search
            </button>
            {query ? (
              <Link href={`/${workspace.slug}/members`} className="btn-ghost">
                Clear
              </Link>
            ) : null}
          </form>
        ) : null}
        {members.length === 0 && query ? (
          <p className="muted-copy">No members match “{query}”.</p>
        ) : members.length === 0 ? (
          <div className="empty-state">
            <span className="material-symbols-outlined" aria-hidden="true">
              group
            </span>
            <h2>No members yet</h2>
            <p>Send an email invitation or create a bulk invite link for your workspace.</p>
            <button type="button" className="btn-primary" onClick={() => setInviteOpen(true)}>
              Invite first member
            </button>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Member</th>
                  <th>Level</th>
                  <th>Role</th>
                  <th title="For the newest dues cycle">Current dues</th>
                  <th>Email</th>
                  {canManage ? <th className="member-actions">Actions</th> : null}
                </tr>
              </thead>
              <tbody>
                {members.map((member) => (
                  <tr key={member.id}>
                    <td>
                      <div className="member-name">
                        <span className="member-avatar">{initials(member.full_name)}</span>
                        <strong>{member.full_name}</strong>
                      </div>
                    </td>
                    <td>{member.level || "-"}</td>
                    <td>{member.role}</td>
                    <td>
                      <span className={`status-pill ${DUES_PILL[member.dues_status ?? ""] ?? ""}`}>
                        {DUES_LABEL[member.dues_status ?? ""] ?? "No dues yet"}
                      </span>
                    </td>
                    <td>{member.email || "-"}</td>
                    {canManage ? (
                      <td className="member-actions">
                        <div className="action-row">
                          {member.can_change_role ? (
                            <button
                              type="button"
                              className="btn-ghost-sm"
                              aria-label={`Change role for ${member.full_name}`}
                              onClick={() => manage(member, "role")}
                            >
                              Change role
                            </button>
                          ) : null}
                          {member.can_remove ? (
                            <button
                              type="button"
                              className="btn-ghost-sm"
                              aria-label={`Remove ${member.full_name}`}
                              onClick={() => manage(member, "remove")}
                            >
                              Remove
                            </button>
                          ) : null}
                        </div>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager
          page={page}
          pageSize={pageSize}
          total={membersPage.total}
          basePath={`/${workspace.slug}/members`}
          params={{ q: query }}
          noun="members"
        />
      </section>

      {managing ? (
        <ManageMemberDialog
          workspace={workspace}
          member={managing.member}
          action={managing.action}
          onClose={() => setManaging(null)}
          onDone={onManaged}
        />
      ) : null}

      {inviteOpen ? (
        <div className="modal-backdrop" role="presentation" onClick={() => setInviteOpen(false)}>
          <section
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="invite-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="card-head compact">
              <div>
                <p className="eyebrow">Invite</p>
                <h2 id="invite-title">Invite members</h2>
              </div>
              <button type="button" className="icon-button" aria-label="Close invite modal" onClick={() => setInviteOpen(false)}>
                <span className="material-symbols-outlined" aria-hidden="true">
                  close
                </span>
              </button>
            </div>

            <div className="invite-link-box">
              <span>{inviteUrl || "No link for you to copy yet. Generate one to share."}</span>
              <div className="invite-link-actions">
                <button type="button" className="btn-secondary" onClick={createInviteLink} disabled={loading || !roleId}>
                  {inviteUrl ? "New link" : "Generate link"}
                </button>
                {inviteUrl ? (
                  <button type="button" className="btn-secondary" onClick={copyInviteLink}>
                    {copied ? "Copied" : "Copy link"}
                  </button>
                ) : null}
              </div>
            </div>

            {activeLinks.length > 0 ? (
              <div className="invite-modal-list invite-active-links">
                {activeLinks.map((link) => (
                  <div className="invite-modal-row" key={link.id}>
                    <div>
                      <span>Joins as {link.role_name}</span>
                      <strong>{link.expires_at ? `Works until ${new Date(`${link.expires_at.replace(/Z$/, "")}Z`).toLocaleDateString()}` : "Never expires"}</strong>
                    </div>
                    <button type="button" className="btn-secondary" onClick={() => turnOffLink(link)}>
                      Turn off
                    </button>
                  </div>
                ))}
              </div>
            ) : null}

            <form className="form-stack" onSubmit={onSubmit}>
              <label>
                Email
                <input
                  type="email"
                  placeholder="jane@school.edu.ng"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  required
                />
              </label>
              <label>
                Role
                <span className="select-shell">
                  <select value={roleId || ""} onChange={(event) => setRoleId(Number(event.target.value))}>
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
                Personal note
                <textarea
                  rows={3}
                  placeholder="Optional message shown in the invitation email"
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                />
              </label>

              <p className="invite-gmail-hint">
                <GoogleMark size={16} />
                <span>
                  Invites are sent from your Gmail when Google is connected.{" "}
                  <Link href={`/${workspace.slug}/settings/integrations`}>Manage in Integrations</Link>
                </span>
              </p>

              {givesControl ? (
                <GrantCode
                  workspaceSlug={workspace.slug}
                  value={code}
                  onChange={setCode}
                  note="Copy the link as soon as you make it. For safety, it is only shown once."
                />
              ) : null}
              {error ? <p className="form-error">{error}</p> : null}

              {pendingInvitations.length > 0 ? (
                <div className="invite-modal-list">
                  {pendingInvitations.slice(0, 4).map((invitation) => (
                    <div className="invite-modal-row" key={invitation.id}>
                      <div>
                        <span>{invitation.email}</span>
                        <strong>{invitation.role_name} · {deliveryLabel(invitation)}</strong>
                      </div>
                      {invitation.token ? (
                        <button type="button" className="btn-secondary" onClick={() => copyDirectInvite(invitation)}>
                          {copiedInviteId === invitation.id ? "Copied" : "Copy link"}
                        </button>
                      ) : null}
                    </div>
                  ))}
                </div>
              ) : null}

              <div className="form-actions">
                <button type="button" className="btn-ghost" onClick={() => setInviteOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn-primary" disabled={loading}>
                  {loading ? "Sending..." : "Send invitation"}
                </button>
              </div>
            </form>
          </section>
        </div>
      ) : null}
    </section>
  );
}

const DELIVERY_PILL: Record<string, string> = { sent: "ok", failed: "danger", not_configured: "danger" };

/** How the invitation email went, in plain words. Gmail is named because the admin connects it themselves. */
function deliveryLabel(invitation: Invitation) {
  const { email_delivery_status: status, email_delivery_provider: provider, email_delivery_sender: sender } = invitation;
  const copyInstead = invitation.token ? " · copy the link instead" : "";
  if (status === "sent") {
    if (provider === "google") {
      return sender ? `sent from Gmail (${sender})` : "sent from Gmail";
    }
    return "email sent";
  }
  if (status === "sending") {
    return "sending email…";
  }
  if (status === "failed") {
    return `email didn't send${copyInstead}`;
  }
  if (status === "not_configured") {
    return `email isn't set up${copyInstead}`;
  }
  return "email pending";
}

function initials(name: string) {
  return name
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}
