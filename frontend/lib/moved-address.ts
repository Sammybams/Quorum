import { redirect } from "next/navigation";

import { fetchQuorum } from "./upstream";

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

/**
 * Send a visitor who followed an association's old address on to the current one. Server components only.
 * Page data can be a minute old, so the address is checked again first: otherwise, just after an association
 * goes back to an address, two cached pages could send people round in circles.
 */
export async function forwardIfMoved(asked: string, found: string, pathFor: (address: string) => string) {
  if (asked === found) return;
  let current = asked;
  try {
    const res = await fetchQuorum(`${API_URL}/workspaces/slug/${encodeURIComponent(asked)}`, { cache: "no-store" }, 10_000);
    if (res.ok) current = (await res.json()).slug;
  } catch {
    return; // the page itself still works at the old address
  }
  if (current !== asked) redirect(pathFor(current));
}
