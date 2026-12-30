// The address people actually see in their browser (e.g. quorum-taupe.vercel.app today,
// or a custom domain later). Use this for any URL shown or shared in the UI instead of a
// hard-coded domain.
const CONFIGURED_APP_URL = (process.env.NEXT_PUBLIC_APP_URL || "").replace(/\/+$/, "");

export function appOrigin(): string {
  if (typeof window !== "undefined") return window.location.origin;
  return CONFIGURED_APP_URL || "http://localhost:3000";
}

/** Origin without the protocol, for display (e.g. "quorum-taupe.vercel.app"). */
export function appHost(): string {
  return appOrigin().replace(/^https?:\/\//, "");
}

export function campaignPath(workspaceSlug: string, campaignSlug: string) {
  return `/${workspaceSlug}/donate/${campaignSlug}`;
}

export function duesPayPath(workspaceSlug: string, cycleId: number) {
  return `/${workspaceSlug}/pay/${cycleId}`;
}

export function eventPath(workspaceSlug: string, eventSlug: string) {
  return `/${workspaceSlug}/e/${eventSlug}`;
}

