"use client";

import { useEffect, useState } from "react";

import { readSession } from "@/lib/session";

export type HelpViewer = { role: string; can: (permission?: string) => boolean };

/** The signed-in person's role in this workspace. Null until loaded; the server still decides what is allowed. */
export function useHelpViewer(workspaceSlug: string): HelpViewer | null {
  const [viewer, setViewer] = useState<HelpViewer | null>(null);
  useEffect(() => {
    const session = readSession();
    const workspace = session?.workspaces?.find((item) => item.workspace_slug === workspaceSlug);
    if (!workspace) return;
    const permissions = new Set(workspace.permissions);
    setViewer({ role: workspace.role, can: (permission) => !permission || permissions.has(permission) });
  }, [workspaceSlug]);
  return viewer;
}
