import { fetchQuorum } from "@/lib/upstream";

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";
// Null means it doesn't exist. No answer throws, so a sleeping server is never shown as "not found".
const WAIT = 20_000;

export type EventPublic = {
  title: string;
  slug: string;
  event_type: string;
  starts_at: string;
  venue: string | null;
  /** A map link the organisers pasted in; never generated. */
  location_url: string | null;
  description: string | null;
  rsvp_enabled: boolean;
  rsvp_count: number;
  thumbnail_url: string | null;
  workspace_name: string;
  workspace_slug: string;
  verified?: boolean;
  /** Canonical public path, e.g. /{workspace}/e/{slug} */
  path: string;
};

/** Cache tag for one public event page; /api/events/refresh clears it after an edit. */
export function eventCacheTag(workspaceSlug: string, slug: string) {
  return `event:${workspaceSlug}:${slug}`;
}

/** Workspace-scoped lookup used by /{workspace}/e/{slug} pages. */
export async function getWorkspaceEvent(workspaceSlug: string, slug: string): Promise<EventPublic | null> {
  const res = await fetchQuorum(`${API_URL}/public/w/${encodeURIComponent(workspaceSlug)}/e/${encodeURIComponent(slug)}`, {
      next: { revalidate: 60, tags: [eventCacheTag(workspaceSlug, slug)] },
    }, WAIT);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Failed to fetch event: ${res.status}`);
  return res.json();
}

/** Legacy lookup by slug only (old /e/{slug} links); the result's `path` is where to redirect. */
export async function getEventBySlug(slug: string): Promise<EventPublic | null> {
  const res = await fetchQuorum(`${API_URL}/public/e/${slug}`, { next: { revalidate: 60 } }, WAIT);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Failed to fetch event: ${res.status}`);
  return res.json();
}

export function formatEventDate(raw: string): string {
  try {
    return new Date(raw).toLocaleDateString("en-GB", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
  } catch {
    return raw;
  }
}

export function formatEventDateShort(raw: string): string {
  try {
    return new Date(raw).toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
    });
  } catch {
    return raw;
  }
}
