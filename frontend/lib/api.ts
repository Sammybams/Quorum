import { clearSession, readSession, saveSession, type QuorumSession } from "./session";

// Everything goes through the Next.js proxy, which adds the sign-in cookie (see app/api/backend).
const API_BASE_URL = "/api/backend";

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, { cache: "no-store", headers: authHeaders() });
  if (!res.ok) {
    throw new Error(await readError(res));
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
    throw new Error(await readError(res));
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
    throw new Error(await readError(res));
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
    throw new Error(await readError(res));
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
    throw new Error(await readError(res));
  }

  return res.json() as Promise<TResponse>;
}

export async function apiDelete<TResponse = void>(path: string): Promise<TResponse> {
  const res = await fetchWithRefresh(`${API_BASE_URL}${path}`, {
    method: "DELETE",
    headers: authHeaders(),
  });

  if (!res.ok) {
    throw new Error(await readError(res));
  }

  return (res.status === 204 ? undefined : await res.json()) as TResponse;
}

async function readError(res: Response) {
  const fallback = `Request failed: ${res.status} ${res.statusText}`;

  try {
    const data = await res.clone().json();
    if (typeof data?.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data?.detail)) {
      return data.detail.map((item: { msg?: string }) => item.msg || "Invalid field").join(", ");
    }
  } catch {
    const text = await res.text();
    return text || fallback;
  }

  return fallback;
}

async function fetchWithRefresh(input: string, init: RequestInit, allowRefresh = true): Promise<Response> {
  const res = await fetch(input, init);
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
  const res = await fetch(`${API_BASE_URL}/auth/refresh-token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(session?.refresh_token ? { refresh_token: session.refresh_token } : {}),
  });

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
    throw new Error(await readError(res));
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
