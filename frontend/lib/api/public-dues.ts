import { fetchQuorum } from "@/lib/upstream";

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export type PublicDues = {
  workspace_name: string;
  workspace_slug: string;
  verified?: boolean;
  cycle_id: number;
  cycle_name: string;
  amount: number;
  deadline: string | null;
  online_payments: boolean;
  closed?: boolean;
  paid_to: string | null;
};

export type DuesReceiptData = {
  status: "paid" | "pending";
  reference: string;
  workspace_name: string;
  cycle_name: string;
  member_name: string | null;
  amount: number;
  paid_at: string | null;
};

/** `missing` means the dues don't exist; neither field set means the server couldn't be reached. */
export async function getPublicDues(workspaceSlug: string, cycleId: string): Promise<{ dues?: PublicDues; missing?: boolean }> {
  if (!/^\d{1,15}$/.test(cycleId)) return { missing: true };
  try {
    // Never cached: the page names the bank account being paid, so it must not show an old one.
    const res = await fetchQuorum(`${API_URL}/public/w/${encodeURIComponent(workspaceSlug)}/dues/${cycleId}`, { cache: "no-store" }, 20_000);
    if (res.status === 404) return { missing: true };
    if (!res.ok) return {};
    return { dues: await res.json() };
  } catch {
    return {};
  }
}

export function formatNaira(amount: number): string {
  return `NGN ${amount.toLocaleString("en-NG", { maximumFractionDigits: 2 })}`;
}

/** Deadlines are plain dates (2027-02-01), so they must not shift with the time zone. */
export function formatDeadline(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}
