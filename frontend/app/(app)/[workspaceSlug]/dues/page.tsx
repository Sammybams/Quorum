import type { Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";
import DuesClient from "./dues-client";

type Workspace = { id: number; slug: string; name: string };
type DuesCycle = { id: number; workspace_id: number; name: string; amount: number; deadline?: string | null };
type DuesPayment = {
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
type Member = { id: number; full_name: string; email?: string | null };

export default async function DuesPage({ params }: { params: { workspaceSlug: string } }) {
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const [cycles, payments, membersPage] = await Promise.all([
    serverApiGet<DuesCycle[]>(`/workspaces/${workspace.id}/dues-cycles`),
    serverApiGet<DuesPayment[]>(`/workspaces/${workspace.id}/dues-payments`),
    // The dues roster still works from one list; it moves to server-side paging next.
    serverApiGet<Page<Member>>(`/workspaces/${workspace.id}/members?limit=200`),
  ]);
  const members = membersPage.items;

  return <DuesClient workspace={workspace} initialCycles={cycles} initialPayments={payments} members={members} />;
}
