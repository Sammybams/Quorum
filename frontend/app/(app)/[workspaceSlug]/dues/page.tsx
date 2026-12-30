import type { Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";
import DuesClient from "./dues-client";
import { LEDGER_PAGE_SIZE, type DuesCycle, type DuesPayment, type DuesSummary } from "./dues-shared";

type Workspace = { id: number; slug: string; name: string };

export default async function DuesPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const [cycles, summary, payments] = await Promise.all([
    serverApiGet<DuesCycle[]>(`/workspaces/${workspace.id}/dues-cycles`),
    serverApiGet<DuesSummary>(`/workspaces/${workspace.id}/dues-cycles/summary`),
    serverApiGet<Page<DuesPayment>>(`/workspaces/${workspace.id}/dues-payments?limit=${LEDGER_PAGE_SIZE}`),
  ]);

  return <DuesClient workspace={workspace} initialCycles={cycles} initialSummary={summary} initialPayments={payments} />;
}
