import { fetchQuorum } from "@/lib/upstream";

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";
// Null means it doesn't exist. No answer throws, so a sleeping server is never shown as "not found".
const WAIT = 20_000;

export type CampaignPublic = {
  name: string;
  slug: string;
  target_amount: number;
  raised_amount: number;
  status: string;
  progress_pct: number;
  workspace_name: string;
  workspace_slug: string;
  /** Canonical public path, e.g. /{workspace}/donate/{slug} */
  path: string;
  workspace: { name: string; slug: string };
  verified?: boolean;
  funding_streams: Array<{
    id: number;
    name: string;
    stream_type: string;
    target_amount: number | null;
    raised_amount: number;
  }>;
  contributor_count: number;
};

/** Workspace-scoped lookup used by /{workspace}/donate/{slug} pages. */
export async function getWorkspaceCampaign(workspaceSlug: string, slug: string): Promise<CampaignPublic | null> {
  const res = await fetchQuorum(`${API_URL}/public/w/${encodeURIComponent(workspaceSlug)}/donate/${encodeURIComponent(slug)}`, { next: { revalidate: 60 } }, WAIT);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Failed to fetch campaign: ${res.status}`);
  return res.json();
}

/** Legacy lookup by slug only (old /donate/{slug} links); the result's `path` is where to redirect. */
export async function getCampaignBySlug(slug: string): Promise<CampaignPublic | null> {
  const res = await fetchQuorum(`${API_URL}/public/donate/${slug}`, { next: { revalidate: 60 } }, WAIT);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Failed to fetch campaign: ${res.status}`);
  return res.json();
}

export function formatNaira(amount: number): string {
  return `NGN ${amount.toLocaleString("en-NG")}`;
}
