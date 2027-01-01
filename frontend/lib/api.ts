import { clearSession, readSession, saveSession, type QuorumSession } from "./session";
import { FORBIDDEN, MISSING, OFFLINE, PageError, UNAVAILABLE } from "./upstream";

// Everything goes through the Next.js proxy, which adds the sign-in cookie (see app/api/backend).
const API_BASE_URL = "/api/backend";

export async function apiGet<T>(path: string): Promise<T> {
  const load = () => fetchWithRefresh(`${API_BASE_URL}${path}`, { cache: "no-store", headers: authHeaders() });
  let res = await load();
  // Most gaps are short, so try once more before showing a problem.
  if (res.status === 503 && (await isUnavailable(res))) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    res = await load();
  }
  if (!res.ok) {
    throw await problem(res);
  }
  return res.json() as Promise<T>;
}

export async function apiPost<TResponse, TPayload>(path: string, payload: TPayload): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await problem(res);
  }

  return res.json() as Promise<TResponse>;
}

/** Send a file as it is. */
export async function apiUpload<TResponse>(path: string, file: File): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", ...authHeaders() },
    body: file,
  });
  if (!res.ok) {
    throw await problem(res);
  }
  return res.json() as Promise<TResponse>;
}

export async function apiPatch<TResponse, TPayload>(path: string, payload: TPayload): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await problem(res);
  }

  return res.json() as Promise<TResponse>;
}

export async function apiPut<TResponse, TPayload>(path: string, payload: TPayload): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw await problem(res);
  }

  return res.json() as Promise<TResponse>;
}

export async function apiDelete<TResponse = void>(path: string): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "DELETE",
    headers: authHeaders(),
  });

  if (!res.ok) {
    throw await problem(res);
  }

  return (res.status === 204 ? undefined : await res.json()) as TResponse;
}

/** The message to show, and for a page that can't be shown at all, which kind of problem it is. */
async function problem(res: Response) {
  const message = await readError(res);
  const kind = res.status === 403 ? FORBIDDEN : res.status === 404 ? MISSING : res.status === 503 ? UNAVAILABLE : "";
  return new PageError(kind, message);
}

async function readError(res: Response) {
  let detail: unknown;
  try {
    detail = (await res.json())?.detail;
  } catch {
    // Not from Quorum (a web page, say). Never show it.
  }
  if (res.status === 401 && (typeof detail !== "string" || /token|refresh session/i.test(detail))) {
    return "You've been signed out. Sign in again to carry on.";
  }
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) return [...new Set(detail.map(fieldProblem))].join(" ");
  if (res.status === 413) return "That's too large to send.";
  if (res.status === 429) return "That's too many tries. Wait a minute, then try again.";
  return res.status >= 500
    ? "Something went wrong on our side. Try again in a moment."
    : "That didn't work. Refresh the page and try again.";
}

/** One thing wrong with what was sent, such as "Amount is missing." */
function fieldProblem(item: { msg?: string; type?: string; loc?: Array<string | number> }): string {
  const name = [...(item.loc || [])].reverse().find((part) => typeof part === "string" && part !== "body" && part !== "query");
  const words = typeof name === "string" ? name.replace(/_(id|ids|at|url)$/, "").replace(/_/g, " ") : "something you entered";
  const field = words.charAt(0).toUpperCase() + words.slice(1);
  const message = item.msg || "";
  const size = message.match(/\d[\d,.]*/)?.[0].replace(/\.$/, "");
  switch (item.type) {
    case "missing":
      return `${field} is missing.`;
    case "string_too_short":
      return size === "1" ? `${field} is empty.` : `${field} needs at least ${size} characters.`;
    case "string_too_long":
      return `${field} is too long. The limit is ${size} characters.`;
    case "greater_than":
      return `${field} must be more than ${size}.`;
    case "greater_than_equal":
      return `${field} must be ${size} or more.`;
    case "less_than":
    case "less_than_equal":
      return `${field} is too large.`;
    case "value_error": // written by us, as a sentence
      return /[.!?]$/.test(message) ? message : `${message}.`;
    default:
      return `${field} isn't right. Check it and try again.`;
  }
}

async function isUnavailable(res: Response) {
  return Boolean((await res.clone().json().catch(() => null))?.unavailable);
}

/** fetch, with the browser's own wording ("Failed to fetch") replaced. */
async function send(input: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch {
    const changing = init.method && init.method !== "GET";
    throw new PageError(
      OFFLINE,
      changing
        ? "We couldn't reach Quorum. Check your internet, and check whether it saved before you try again."
        : "We couldn't reach Quorum. Check your internet, then try again.",
    );
  }
}

async function fetchWithRefresh(input: string, init: RequestInit, allowRefresh = true): Promise<Response> {
  const res = await send(input, init);
  if (res.status !== 401 || !allowRefresh || typeof window === "undefined" || input.endsWith("/auth/login")) {
    return res;
  }

  const refreshed = await refreshSession();
  if (!refreshed) {
    return res;
  }

  return fetchWithRefresh(input, init, false);
}

let refreshInFlight: Promise<boolean> | null = null;

// Refresh tokens are single-use, so concurrent 401s must share one refresh call;
// otherwise the second refresh fails and signs the user out.
export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = doRefreshSession().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function doRefreshSession(): Promise<boolean> {
  const session = readSession();
  // The refresh token is in an httpOnly cookie. A session saved by an older version still has
  // it in localStorage: send it once so the proxy can move it into the cookie.
  const res = await send(`${API_BASE_URL}/auth/refresh-token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(session?.refresh_token ? { refresh_token: session.refresh_token } : {}),
  });

  // Only an answer from Quorum ends the session. A server that is waking up must not sign people out.
  if (res.status >= 500 || res.status === 429) {
    throw await problem(res);
  }
  if (!res.ok) {
    clearSession();
    return false;
  }

  const refreshed = (await res.json()) as QuorumSession;
  saveSession({
    ...(session || {}),
    ...refreshed,
    workspaces: refreshed.workspaces || session?.workspaces,
  });
  return true;
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, { headers: authHeaders() });
  if (!res.ok) {
    throw await problem(res);
  }
  const url = URL.createObjectURL(await res.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

// The proxy attaches the sign-in cookie; nothing to add here. Kept so call sites stay simple.
function authHeaders(): HeadersInit {
  return {};
}

/** Ask the Next server to drop its cached copy of an event's public page (best effort). */
export function refreshPublicEvent(workspaceId: number, eventId: number): void {
  fetch("/api/events/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ workspaceId, eventId }),
  }).catch(() => undefined);
}

export { API_BASE_URL };
