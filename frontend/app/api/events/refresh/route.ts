import { revalidateTag } from "next/cache";
import { NextRequest, NextResponse } from "next/server";

import { eventCacheTag } from "@/lib/api/events";
import { ACCESS_TOKEN_COOKIE } from "@/lib/session";

const API_BASE_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

/**
 * Public event pages cache their data for 60s. After an organiser edits an event or its cover,
 * the admin page calls this so the public page shows the change straight away. The caller's own
 * token must be able to read the event, so this can't be used to poke arbitrary pages.
 */
export async function POST(request: NextRequest) {
  const token =
    request.headers.get("authorization")?.replace(/^Bearer\s+/i, "") || request.cookies.get(ACCESS_TOKEN_COOKIE)?.value;
  if (!token) return NextResponse.json({ error: "Not signed in" }, { status: 401 });

  let body: { workspaceId?: unknown; eventId?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body" }, { status: 400 });
  }
  const workspaceId = Number(body.workspaceId);
  const eventId = Number(body.eventId);
  if (!Number.isInteger(workspaceId) || !Number.isInteger(eventId)) {
    return NextResponse.json({ error: "workspaceId and eventId are required" }, { status: 400 });
  }

  const auth = { Authorization: `Bearer ${token}` };
  const [workspaceRes, eventRes] = await Promise.all([
    fetch(`${API_BASE_URL}/workspaces/${workspaceId}`, { headers: auth, cache: "no-store" }),
    fetch(`${API_BASE_URL}/workspaces/${workspaceId}/events/${eventId}`, { headers: auth, cache: "no-store" }),
  ]);
  if (!workspaceRes.ok || !eventRes.ok) {
    return NextResponse.json({ error: "Event not found" }, { status: 404 });
  }
  const workspace = (await workspaceRes.json()) as { slug: string };
  const event = (await eventRes.json()) as { slug: string };
  revalidateTag(eventCacheTag(workspace.slug, event.slug));
  return NextResponse.json({ refreshed: true });
}
