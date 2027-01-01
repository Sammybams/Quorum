import { NextRequest, NextResponse } from "next/server";

import { fetchQuorum } from "@/lib/upstream";
import { ACCESS_COOKIE, REFRESH_COOKIE, clearAuthCookies, setAuthCookies } from "@/lib/auth-cookies";

/**
 * The browser's only way to the Quorum API.
 *
 * Sign-in tokens live in httpOnly cookies, so page scripts (and anything injected into them)
 * can't read them. This route attaches the access token to each call, keeps the tokens out of
 * responses, and tells the API the visitor's real IP so rate limits apply per person rather than
 * to the whole frontend.
 */

const API_BASE_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";
const PROXY_SECRET = process.env.INTERNAL_PROXY_SECRET || "";

const FORWARD_REQUEST_HEADERS = ["content-type", "accept", "accept-language"];
const FORWARD_RESPONSE_HEADERS = ["content-type", "content-disposition", "retry-after", "cache-control"];

export const dynamic = "force-dynamic";

function clientIp(request: NextRequest): string {
  // On Vercel, x-real-ip / the first x-forwarded-for entry are set by Vercel's edge, not the client.
  return (
    request.headers.get("x-real-ip") ||
    request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ||
    ""
  );
}

function sameOrigin(request: NextRequest): boolean {
  // Cookies make this route a CSRF target, so writes must come from our own pages.
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin" && site !== "none") return false;
  const origin = request.headers.get("origin");
  if (!origin) return true;
  try {
    return new URL(origin).host === request.headers.get("host");
  } catch {
    return false;
  }
}

async function handle(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const method = request.method.toUpperCase();
  const isWrite = !["GET", "HEAD", "OPTIONS"].includes(method);
  if (isWrite && !sameOrigin(request)) {
    return NextResponse.json({ detail: "Cross-site request blocked." }, { status: 403 });
  }

  const segments = (await params).path;
  if (segments.some((segment) => segment === "." || segment === "..")) {
    return NextResponse.json({ detail: "Not found" }, { status: 404 });
  }
  const path = segments.map(encodeURIComponent).join("/");
  const isRefresh = path === "auth/refresh-token";
  const isLogout = path === "auth/logout";
  const secure = request.nextUrl.protocol === "https:";

  const headers = new Headers();
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const access = request.cookies.get(ACCESS_COOKIE)?.value;
  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  if (access) headers.set("authorization", `Bearer ${access}`);
  const ip = clientIp(request);
  if (PROXY_SECRET && ip) {
    headers.set("x-quorum-client-ip", ip);
    headers.set("x-quorum-proxy-secret", PROXY_SECRET);
  }

  let body: BodyInit | undefined;
  if (isRefresh || isLogout) {
    // The tokens come from the cookies. A body token is accepted once, to move sessions
    // saved by older versions of the app (which kept tokens in localStorage) onto cookies.
    const sent = (await request.json().catch(() => ({}))) as { refresh_token?: string };
    const payload = isRefresh
      ? { refresh_token: refresh || sent.refresh_token || "" }
      : { refresh_token: refresh || sent.refresh_token || null, access_token: access || null };
    body = JSON.stringify(payload);
    headers.set("content-type", "application/json");
  } else if (isWrite) {
    body = await request.arrayBuffer();
  }

  let upstream: Response;
  try {
    upstream = await fetchQuorum(`${API_BASE_URL}/${path}${request.nextUrl.search}`, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    }, isWrite ? undefined : 25_000); // reading again is harmless, so don't leave people waiting on a sleeping server
  } catch (error) {
    const delivered = error instanceof Error && error.message === "unknown";
    return NextResponse.json(
      {
        detail: delivered
          ? "Quorum didn't confirm that. It may or may not have been saved, so check before you try again."
          : "Quorum isn't answering right now. Wait a moment, then try again.",
        unavailable: true,
      },
      { status: 503 },
    );
  }

  if (upstream.status === 500) {
    return NextResponse.json({ detail: "Something went wrong on our side. Try again in a moment." }, { status: 500 });
  }

  const responseHeaders = new Headers();
  for (const name of FORWARD_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }

  if (isLogout) {
    const response = new NextResponse(upstream.body, { status: upstream.status, headers: responseHeaders });
    clearAuthCookies(response.cookies, secure);
    return response;
  }

  const isJson = (upstream.headers.get("content-type") || "").includes("application/json");
  if (!isJson || !upstream.ok) {
    const response = new NextResponse(upstream.body, { status: upstream.status, headers: responseHeaders });
    if (isRefresh && upstream.status === 401) clearAuthCookies(response.cookies, secure);
    return response;
  }

  // Any successful sign-in (login, register, demo, refresh, invite accept) returns tokens:
  // move them into cookies and hand the page the rest.
  const data = await upstream.json();
  if (data && typeof data === "object" && !Array.isArray(data) && typeof data.access_token === "string") {
    const { access_token, refresh_token, ...rest } = data as Record<string, unknown>;
    const response = NextResponse.json(rest, { status: upstream.status, headers: responseHeaders });
    setAuthCookies(
      response.cookies,
      { access_token: access_token as string, refresh_token: typeof refresh_token === "string" ? refresh_token : undefined },
      secure,
    );
    return response;
  }
  return NextResponse.json(data, { status: upstream.status, headers: responseHeaders });
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
