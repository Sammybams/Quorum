import { serverApiGet } from "@/lib/server-api";
import { firstParam, pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";

import MembersClient from "./members-client";

type Workspace = { id: number; slug: string; name: string };
type Member = {
  id: number;
  full_name: string;
  level?: string;
  email?: string;
  role: string;
  dues_status?: string;
  role_id: number;
  can_change_role?: boolean;
  can_remove?: boolean;
};

export default async function MembersPage(
  props: {
    params: Promise<{ workspaceSlug: string }>;
    searchParams?: Promise<Record<string, string | string[] | undefined>>;
  }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const page = pageNumber(searchParams);
  const q = firstParam(searchParams, "q");
  const members = await serverApiGet<Page<Member>>(`/workspaces/${workspace.id}/members?${pageQuery(page, { q })}`);

  return <MembersClient workspace={workspace} members={members} page={page} pageSize={PAGE_SIZE} query={q} />;
}
