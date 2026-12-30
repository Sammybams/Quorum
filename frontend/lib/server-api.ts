// Server-only API helpers for server components. Do not import from client components.
import { cookies, headers } from "next/headers";
import { notFound, redirect } from "next/navigation";

import { ACCESS_TOKEN_COOKIE } from "./session";

const API_BASE_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export const PATHNAME_HEADER = "x-quorum-pathname";

/**
 * GET an authenticated endpoint as the signed-in user (token read from the cookie mirrored by saveSession).
 * - 401: sends the browser to /session/refresh, which refreshes the token and comes back (or goes to /login).
 * - 404: renders the nearest not-found page.
 */
export async function serverApiGet<T>(path: string): Promise<T> {
  const token = (await cookies()).get(ACCESS_TOKEN_COOKIE)?.value;
  const res = await fetch(`${API_BASE_URL}${path}`, {
    cache: "no-store",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });

  if (res.status === 401) {
    const current = (await headers()).get(PATHNAME_HEADER) || "/";
    redirect(`/session/refresh?next=${encodeURIComponent(current)}`);
  }
  if (res.status === 404) {
    notFound();
  }
  if (!res.ok) {
    let detail = `Request failed: ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") detail = data.detail;
    } catch {
      // keep default message
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}
