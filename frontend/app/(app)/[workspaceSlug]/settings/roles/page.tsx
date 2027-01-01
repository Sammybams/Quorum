"use client";

import { FormEvent, useEffect, useState, use } from "react";

import GrantCode from "@/components/grant-code";
import { SkeletonLines } from "@/components/skeleton";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import { controlsMoney } from "@/lib/two-step";
import { usePageFailure } from "@/lib/use-page-failure";

type Workspace = { id: number; slug: string; name: string };
type Role = {
  id: number;
  workspace_id: number;
  key: string;
  name: string;
  description?: string;
  is_system_role: boolean;
  permissions: string[];
};

const permissionGroups: Array<[string, string[]]> = [
  ["Members", ["members.view", "members.invite", "members.edit", "members.remove"]],
  ["Dues", ["dues.view", "dues.manage", "dues.confirm_payment"]],
  ["Events", ["events.view", "events.manage", "events.attendance"]],
  ["Meetings", ["meetings.view", "meetings.manage", "meetings.publish_minutes"]],
  ["Campaigns", ["campaigns.view", "campaigns.manage", "campaigns.confirm_contribution"]],
  ["Reports", ["reports.view", "reports.generate"]],
  ["Platform", ["dashboard.view", "settings.view", "settings.edit", "roles.manage", "integrations.manage", "billing.manage"]],
];

export default function RolesPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const failPage = usePageFailure();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [roles, setRoles] = useState<Role[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["dashboard.view"]);
  const [editingRole, setEditingRole] = useState<Role | null>(null);
  const [code, setCode] = useState("");
  // People may already have this role, so adding control of money to it takes a code.
  const givesControl = editingRole !== null && controlsMoney(permissions.filter((item) => !editingRole.permissions.includes(item)));
  // People with this role may have copied links or invitations it could give until now.
  const stopsInvites =
    editingRole !== null &&
    editingRole.permissions.includes("members.invite") &&
    editingRole.permissions.some((item) => !permissions.includes(item));
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const foundWorkspace = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        const foundRoles = await apiGet<Role[]>(`/workspaces/${foundWorkspace.id}/roles`);
        setWorkspace(foundWorkspace);
        setRoles(foundRoles);
      } catch (err) {
        failPage(err);
      } finally {
        setLoading(false);
      }
    }

    load();
  }, [params.workspaceSlug, failPage]);

  async function createRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace) {
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const role = await apiPost<Role, { name: string; description?: string; permissions: string[] }>(
        `/workspaces/${workspace.id}/roles`,
        {
          name,
          description: description || undefined,
          permissions,
        },
      );
      setRoles((current) => [...current, role]);
      setName("");
      setDescription("");
      setPermissions(["dashboard.view"]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create role.");
    } finally {
      setSaving(false);
    }
  }

  async function saveRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !editingRole) {
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const role = await apiPatch<Role, { name: string; description?: string; permissions: string[]; code?: string }>(
        `/workspaces/${workspace.id}/roles/${editingRole.id}`,
        {
          name,
          description: description || undefined,
          permissions,
          code: (givesControl && code) || undefined,
        },
      );
      setRoles((current) => current.map((item) => (item.id === role.id ? role : item)));
      resetForm();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update role.");
    } finally {
      setSaving(false);
    }
  }

  function startEditing(role: Role) {
    setCode("");
    setEditingRole(role);
    setName(role.name);
    setDescription(role.description || "");
    setPermissions(role.permissions);
  }

  function resetForm() {
    setCode("");
    setEditingRole(null);
    setName("");
    setDescription("");
    setPermissions(["dashboard.view"]);
  }

  function togglePermission(permission: string) {
    setPermissions((current) =>
      current.includes(permission) ? current.filter((item) => item !== permission) : [...current, permission],
    );
  }

  return (
    <section className="page-stack">
      <header className="page-head">
        <p className="eyebrow">Settings</p>
        <h1>Roles & permissions</h1>
        <p>Define what each exco or member role can see and do across this workspace.</p>
      </header>

      {error && !workspace ? <p className="form-error">{error}</p> : null}

      <section className="settings-grid">
        <article className="panel-card settings-roles-card">
          <div className="card-head">
            <h2>Workspace roles</h2>
          </div>
          {loading ? (
            <SkeletonLines lines={5} label="Loading roles" />
          ) : (
            <div className="role-list">
              {roles.map((role) => (
                <button
                  key={role.id}
                  type="button"
                  className={`role-card ${editingRole?.id === role.id ? "active" : ""}`}
                  onClick={() => startEditing(role)}
                >
                  <div className="role-card-main">
                    <div>
                      <h3>{role.name}</h3>
                      <p>{role.description || (role.is_system_role ? "System role" : "Custom role")}</p>
                    </div>
                    <span className={`status-pill ${role.is_system_role ? "ok" : "pending"}`}>
                      {role.is_system_role ? "System" : "Custom"}
                    </span>
                  </div>
                  <div className="permission-chips">
                    {role.permissions.slice(0, 10).map((permission) => (
                      <span key={permission}>{permission}</span>
                    ))}
                    {role.permissions.length > 10 ? <span>+{role.permissions.length - 10} more</span> : null}
                  </div>
                </button>
              ))}
            </div>
          )}
        </article>

        <article className="panel-card settings-editor-card">
          <div className="card-head compact">
            <h2>{editingRole ? "Edit role" : "Create role"}</h2>
            {editingRole ? (
              <button type="button" className="btn-ghost" onClick={resetForm}>
                New role
              </button>
            ) : null}
          </div>
          <form className="form-stack" onSubmit={editingRole ? saveRole : createRole}>
            <label>
              Role name
              <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Events Lead" required />
            </label>
            <label>
              Description
              <textarea
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="What this role is responsible for"
                rows={3}
              />
            </label>
            <div className="permission-picker">
              {permissionGroups.map(([group, groupPermissions]) => (
                <div key={group}>
                  <strong>{group}</strong>
                  {(groupPermissions as string[]).map((permission) => (
                    <label key={permission} className="checkbox-row">
                      <input
                        type="checkbox"
                        checked={permissions.includes(permission)}
                        onChange={() => togglePermission(permission)}
                      />
                      <span>{permission}</span>
                    </label>
                  ))}
                </div>
              ))}
            </div>
            {stopsInvites ? (
              <p className="muted-copy">
                {permissions.includes("members.invite")
                  ? "If anyone has this role, join links and pending invitations for stronger roles will stop working. You can make new ones."
                  : "If anyone has this role, all join links, and pending invitations they sent or could have copied, will stop working. You can make new ones."}
              </p>
            ) : null}
            {givesControl ? <GrantCode workspaceSlug={params.workspaceSlug} value={code} onChange={setCode} /> : null}
            {error ? <p className="form-error">{error}</p> : null}
            {editingRole?.key === "owner" ? <p className="muted-copy">This role always has full access, so it can&apos;t be changed.</p> : null}
            <button type="submit" className="btn-primary" disabled={saving || editingRole?.key === "owner"}>
              {saving ? "Saving..." : editingRole ? "Save role" : "Create role"}
            </button>
          </form>
        </article>
      </section>
    </section>
  );
}
