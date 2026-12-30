/** Shared by the dues server page and its client component (a "use client" module can't export values to the server). */

export const LEDGER_PAGE_SIZE = 20;

export type DuesCycle = { id: number; workspace_id: number; name: string; amount: number; deadline?: string | null };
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
