export type QuorumSession = {
  workspace_slug: string;
  workspace_name: string;
  member_id: number;
  member_name: string;
  member_role: string;
  user_id?: number;
  role_key?: string;
  token_type?: string;
  /** Only on sessions saved by older versions; tokens now live in httpOnly cookies. */
  access_token?: string;
  refresh_token?: string;
  workspaces?: QuorumWorkspace[];
};

export type QuorumWorkspace = {
  workspace_slug: string;
  workspace_name: string;
  member_id: number;
  role: string;
  role_key: string;
  permissions: string[];
};

/** Whether the signed-in person's role lets them do this in a workspace. The server always checks again. */
export function can(session: QuorumSession | null, workspaceSlug: string, permission: string) {
  return Boolean(session?.workspaces?.find((item) => item.workspace_slug === workspaceSlug)?.permissions?.includes(permission));
}

/** Keep the saved session in step when an association's name or web address has changed. */
export function renameWorkspace(from: string, to: { slug: string; name: string }): QuorumSession | null {
  const session = readSession();
  if (!session) return null;
  const isCurrent = session.workspace_slug === from || session.workspace_slug === to.slug;
  const next: QuorumSession = {
    ...session,
    ...(isCurrent ? { workspace_slug: to.slug, workspace_name: to.name } : {}),
    workspaces: session.workspaces?.map((item) =>
      item.workspace_slug === from || item.workspace_slug === to.slug
        ? { ...item, workspace_slug: to.slug, workspace_name: to.name }
        : item,
    ),
  };
  saveSession(next);
  return next;
}

/** The session, now in one of the person's other associations. */
export function inWorkspace(session: QuorumSession, workspace: QuorumWorkspace): QuorumSession {
  return {
    ...session,
    workspace_slug: workspace.workspace_slug,
    workspace_name: workspace.workspace_name,
    member_id: workspace.member_id,
    member_role: workspace.role,
    role_key: workspace.role_key,
  };
}

/** Sent when the signed-in person changes their own details, so the top bar shows the new name. */
export const SESSION_CHANGED = "quorum-session-changed";

/** "Ada Obi" becomes "AO". */
export function initialsOf(name?: string): string {
  const parts = (name || "").trim().split(/\s+/).filter(Boolean);
  return parts.map((part) => part[0]).join("").slice(0, 2).toUpperCase() || "Q";
}

const SESSION_KEY = "quorum_session";
const LAST_WORKSPACE_KEY = "quorum_last_workspace";
// Cookie set (httpOnly) by /api/backend when the user signs in; server components read it.
export const ACCESS_TOKEN_COOKIE = "quorum_access_token";

/**
 * Stores who is signed in and to which workspace, for the UI. The tokens themselves are
 * kept in httpOnly cookies by /api/backend and never stored here.
 */
export function saveSession(session: QuorumSession) {
  if (typeof window === "undefined") {
    return;
  }

  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { access_token, refresh_token, ...profile } = session;
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(profile));
  if (session.workspace_slug) {
    window.localStorage.setItem(LAST_WORKSPACE_KEY, session.workspace_slug);
  }
}

export function readSession(): QuorumSession | null {
  if (typeof window === "undefined") {
    return null;
  }

  const value = window.localStorage.getItem(SESSION_KEY);
  if (!value) {
    return null;
  }

  try {
    return JSON.parse(value) as QuorumSession;
  } catch {
    window.localStorage.removeItem(SESSION_KEY);
    return null;
  }
}

export function clearSession() {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.removeItem(SESSION_KEY);
}

export function readLastWorkspaceSlug(): string {
  if (typeof window === "undefined") {
    return "";
  }

  return window.localStorage.getItem(LAST_WORKSPACE_KEY) || "";
}
