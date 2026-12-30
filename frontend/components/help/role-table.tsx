"use client";

import { useEffect, useState } from "react";

import { apiGet } from "@/lib/api";
import { PERMISSION_LABELS } from "@/lib/help";

type Role = { id: number; name: string; permissions: string[] };

/** Who can do what, from this workspace's real roles, so custom roles are included. */
export default function RoleTable({ workspaceSlug, yourRole }: { workspaceSlug: string; yourRole?: string }) {
  const [roles, setRoles] = useState<Role[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    apiGet<{ id: number }>(`/workspaces/slug/${workspaceSlug}`)
      .then((workspace) => apiGet<Role[]>(`/workspaces/${workspace.id}/roles`))
      .then(setRoles)
      .catch(() => setFailed(true));
  }, [workspaceSlug]);

  return (
    <section className="panel-card help-task" id="who-can">
      <h2>Who can do what</h2>
      {failed ? <p>The list of roles couldn&apos;t be loaded. Refresh the page to try again.</p> : null}
      {!roles && !failed ? <p>Loading roles…</p> : null}
      {roles ? (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Who can do what">
          <table className="data-table help-role-table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                {roles.map((role) => (
                  <th scope="col" key={role.id}>
                    {role.name}
                    {role.name === yourRole ? " (you)" : ""}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {PERMISSION_LABELS.map(([permission, label]) => (
                <tr key={permission}>
                  <th scope="row">{label}</th>
                  {roles.map((role) => (
                    <td key={role.id}>{role.permissions.includes(permission) ? "Yes" : "–"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
