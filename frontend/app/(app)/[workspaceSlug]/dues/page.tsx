import { firstParam, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";
import DuesClient from "./dues-client";
import { LEDGER_PAGE_SIZE, type DuesCycle, type DuesPayment, type DuesSummary, type PayoutStatus } from "./dues-shared";

type Workspace = { id: number; slug: string; name: string };

export default async function DuesPage(props: {
  params: Promise<{ workspaceSlug: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await props.params;
  const openId = Number(firstParam(await props.searchParams, "open")) || null;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const [cycles, summary, payments, payouts] = await Promise.all([
    serverApiGet<DuesCycle[]>(`/workspaces/${workspace.id}/dues-cycles`),
    serverApiGet<DuesSummary>(`/workspaces/${workspace.id}/dues-cycles/summary`),
    serverApiGet<Page<DuesPayment>>(`/workspaces/${workspace.id}/dues-payments?limit=${LEDGER_PAGE_SIZE}`),
    // Only decides whether to offer online payment, so a failure here must not take the page down.
    serverApiGet<PayoutStatus>(`/workspaces/${workspace.id}/payout-account`).catch(
      (): PayoutStatus => ({ open: false, ready: false, can_manage: false }),
    ),
  ]);

  return (
    <DuesClient workspace={workspace} initialCycles={cycles} initialSummary={summary} initialPayments={payments} payouts={payouts} initialOpenId={openId} />
  );
}
