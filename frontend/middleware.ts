import { NextRequest, NextResponse } from "next/server";

import { fetchQuorum } from "@/lib/upstream";

// Top-level pages that are never short links. Keep in sync with RESERVED_TOP_LEVEL in
// app/utils/urls.py (the backend refuses these names for workspaces and short links).
const RESERVED_PATHS = new Set([
  "_next",
  "about",
  "admin",
  "announcements",
  "api",
  "app",
  "auth",
  "budgets",
  "campaigns",
  "dashboard",
  "donate",
  "dues",
  "e",
  "events",
  "favicon.ico",
  "forgot-password",
  "fundraising",
  "help",
  "invites",
  "join",
  "link-expired",
  "links",
  "login",
  "logout",
  "meetings",
  "members",
  "payments",
  "portal",
  "pricing",
  "privacy",
  "public",
  "r",
  "register",
  "report",
  "reports",
  "reset-password",
  "robots.txt",
  "session",
  "settings",
  "signup",
  "sitemap.xml",
  "static",
  "support",
  "tasks",
  "terms",
  "verify-email",
  "w",
  "www",
]);

// Optional: serve each workspace portal on its own subdomain ({workspace}.example.com) once a
// custom domain with wildcard DNS is set up. Off unless NEXT_PUBLIC_ROOT_DOMAIN is configured.
const ROOT_DOMAIN = (process.env.NEXT_PUBLIC_ROOT_DOMAIN || "").toLowerCase();

const PATHNAME_HEADER = "x-quorum-pathname";

// Forwards the current path so server components can send the user back here after a session refresh.
function passThrough(request: NextRequest) {
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set(PATHNAME_HEADER, `${request.nextUrl.pathname}${request.nextUrl.search}`);
  return NextResponse.next({ request: { headers: requestHeaders } });
}

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const hostname = request.headers.get("host") ?? "";
  const host = hostname.toLowerCase().split(":")[0];
  const isWorkspaceSubdomain =
    Boolean(ROOT_DOMAIN) && host.endsWith(`.${ROOT_DOMAIN}`) && host !== `www.${ROOT_DOMAIN}`;

  if (isWorkspaceSubdomain) {
    const workspace = host.slice(0, -(ROOT_DOMAIN.length + 1));
    const url = request.nextUrl.clone();
    url.pathname = `/portal/${workspace}${pathname === "/" ? "" : pathname}`;
    return NextResponse.rewrite(url);
  }

  const segments = pathname.split("/").filter(Boolean);
  if (segments.length !== 1) {
    return passThrough(request);
  }

  const [segment] = segments;
  if (RESERVED_PATHS.has(segment) || segment.includes(".")) {
    return passThrough(request);
  }

  try {
    const resolveRes = await fetchQuorum(`${API_URL}/public/resolve/${segment}`, { next: { revalidate: 60 } }, 15_000);

    if (resolveRes.status === 410) {
      const expiredUrl = request.nextUrl.clone();
      expiredUrl.pathname = "/link-expired";
      expiredUrl.searchParams.set("slug", segment);
      return NextResponse.rewrite(expiredUrl);
    }

    if (!resolveRes.ok) {
      return passThrough(request);
    }

    const resolveData = (await resolveRes.json()) as { destination: string; link_id: number };

    fetch(`${API_URL}/public/click`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        link_id: resolveData.link_id,
        referer: request.headers.get("referer") ?? "direct",
        user_agent: request.headers.get("user-agent") ?? "",
      }),
    }).catch(() => {});

    return NextResponse.redirect(resolveData.destination, { status: 307 });
  } catch {
    // The link may be fine, so say we're starting up, not that it doesn't exist.
    const startingUrl = request.nextUrl.clone();
    startingUrl.pathname = "/session/starting";
    return NextResponse.rewrite(startingUrl);
  }
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
