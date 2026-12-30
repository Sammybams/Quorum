"use client";

import { FormEvent, useEffect, useState } from "react";

import GrantCode from "@/components/grant-code";
import { apiDelete, apiGet, apiPatch } from "@/lib/api";
import { controlsMoney } from "@/lib/two-step";

export type ManageAction = "role" | "remove";
type Role = { id: number; name: string; description?: string | null; permissions: string[]; can_assign?: boolean };
type Result = { message: string };

/** Change a member's role, or remove them after a confirmation. */
export default function ManageMemberDialog({
  workspace,
  member,
  action,
  onClose,
  onDone,
}: {
  workspace: { id: number; name: string; slug: string };
  member: { id: number; full_name: string; role: string; role_id: number };
  action: ManageAction;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [roles, setRoles] = useState<Role[] | null>(null);
  const [roleId, setRoleId] = useState(member.role_id);
  const [code, setCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = `/workspaces/${workspace.id}/members/${member.id}`;
  const removing = action === "remove";

  useEffect(() => {
    apiGet<Role[]>(`/workspaces/${workspace.id}/roles`)
      .then(setRoles)
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load roles."));
  }, [workspace.id]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !saving) {
        onClose();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, saving]);

  const current = roles?.find((role) => role.id === member.role_id);
  const chosen = roles?.find((role) => role.id === roleId);
  const canInvite = (role?: Role) => Boolean(role?.permissions.includes("members.invite"));
  const stopsInvites = canInvite(current) && (removing || (chosen !== undefined && !canInvite(chosen)));
  // A weaker role that can still invite: only invitations and links for roles it couldn't give stop.
  const covers = (role: Role, other: Role) => other.permissions.every((permission) => role.permissions.includes(permission));
  const stoppedRoles =
    current && chosen && canInvite(current) && canInvite(chosen) && !covers(chosen, current)
      ? (roles ?? []).filter((role) => !covers(chosen, role)).map((role) => role.name)
      : [];

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const result = removing
        ? await apiDelete<Result>(path)
        : await apiPatch<Result, { role_id: number; code?: string }>(path, { role_id: roleId, code: code || undefined });
      onDone(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onClick={() => (saving ? undefined : onClose())}>
      <section
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="manage-member-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="card-head compact">
          <div>
            <p className="eyebrow">{member.role}</p>
            <h2 id="manage-member-title">{removing ? `Remove ${member.full_name}?` : `Change role for ${member.full_name}`}</h2>
          </div>
        </div>

        <form className="form-stack" onSubmit={onSubmit}>
          {removing ? (
            <ul className="manage-member-points">
              <li>They lose access to {workspace.name} straight away, even where they&apos;re already signed in.</li>
              <li>Their dues, payments and attendance stay in your records.</li>
              <li>You can invite them again later.</li>
              {stopsInvites ? <li>Invitations they sent, invitations to officer roles and all your join links will stop working. You can make new ones.</li> : null}
            </ul>
          ) : (
            <>
              <label>
                New role
                <span className="select-shell">
                  <select value={roleId} onChange={(event) => setRoleId(Number(event.target.value))} disabled={!roles} autoFocus>
                    {(roles ?? [{ id: member.role_id, name: member.role, permissions: [] }])
                      .filter((role) => role.can_assign || role.id === member.role_id)
                      .map((role) => (
                        <option key={role.id} value={role.id}>
                          {role.name}
                          {role.id === member.role_id ? " (now)" : ""}
                        </option>
                      ))}
                  </select>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    expand_more
                  </span>
                </span>
              </label>
              {chosen?.description ? <p className="muted-copy">{chosen.description}</p> : null}
              {stoppedRoles.length > 0 ? (
                <p className="muted-copy">
                  Join links and pending invitations for these roles will stop working, whoever sent them: {stoppedRoles.join(", ")}. Anyone
                  still waiting will need a new one.
                </p>
              ) : null}
              {stopsInvites ? (
                <p className="muted-copy">
                  This role can&apos;t invite people, so invitations they sent, invitations to stronger roles and all your join links will stop working.
                  You can make new ones.
                </p>
              ) : null}
              {roleId !== member.role_id && controlsMoney(chosen?.permissions) ? (
                <GrantCode workspaceSlug={workspace.slug} value={code} onChange={setCode} />
              ) : null}
            </>
          )}

          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}

          <div className="form-actions">
            <button type="button" className="btn-ghost" onClick={onClose} disabled={saving} autoFocus={removing}>
              Cancel
            </button>
            {removing ? (
              <button type="submit" className="btn-danger-sm manage-member-remove" disabled={saving}>
                {saving ? "Removing…" : "Remove member"}
              </button>
            ) : (
              <button type="submit" className="btn-primary" disabled={saving || roleId === member.role_id}>
                {saving ? "Saving…" : "Save role"}
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
