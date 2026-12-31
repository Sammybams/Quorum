/** Shared by the dues server page and its client component (a "use client" module can't export values to the server). */

export const LEDGER_PAGE_SIZE = 20;

export type DuesCycle = { id: number; workspace_id: number; name: string; amount: number; deadline?: string | null; closed_at?: string | null };
export type DuesPayment = {
  id: number;
  cycle_id: number;
  member_id?: number | null;
  member_name?: string | null;
  amount: number;
  method: string;
  gateway_ref?: string | null;
  status: string;
  created_at: string;
};
export type DuesSummary = {
  member_count: number;
  total_collected: number;
  paid_payments: number;
  pending_payments: number;
  cycles: CycleSummary[];
};
export type CycleSummary = { cycle_id: number; paid_members: number; pending_members: number; collected: number; expected: number };

/** Whether online payments can reach this association's bank account. */
export type PayoutStatus = { open: boolean; ready: boolean; can_manage: boolean };

export function naira(value: number) {
  return `NGN ${Math.round(value).toLocaleString("en-NG")}`;
}

/** Where dues stand: closed, open, or open with the due date gone by. */
export function duesState(dues: DuesCycle): { label: string; tone: string } {
  if (dues.closed_at) return { label: "Closed", tone: "" };
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Africa/Lagos" });
  return dues.deadline && dues.deadline.slice(0, 10) < today ? { label: "Open, past due date", tone: "pending" } : { label: "Open", tone: "ok" };
}
