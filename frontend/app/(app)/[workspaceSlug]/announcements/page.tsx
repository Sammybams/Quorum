import Pager from "@/components/pager";
import { pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";

import AnnouncementsClient from "./announcements-client";

type Workspace = { id: number; slug: string; name: string };
type Announcement = {
  id: number;
  workspace_id: number;
  title: string;
  body: string;
  status: string;
  is_pinned: boolean;
  published_at: string | null;
  scheduled_for?: string | null;
  delivered_at?: string | null;
  delivery_count?: number;
  audience?: string;
  channels?: string[];
  target_role_ids?: number[];
  target_levels?: string[];
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export default async function AnnouncementsPage(
  props: {
    params: Promise<{ workspaceSlug: string }>;
    searchParams?: Promise<Record<string, string | string[] | undefined>>;
  }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const page = pageNumber(searchParams);
  const query = pageQuery(page);
  const [current, archived] = await Promise.all([
    serverApiGet<Page<Announcement>>(`/workspaces/${workspace.id}/announcements?${query}`),
    serverApiGet<Page<Announcement>>(`/workspaces/${workspace.id}/announcements?archived=true&limit=1`),
  ]);

  return (
    <AnnouncementsClient
      key={page}
      workspace={workspace}
      initialAnnouncements={current.items}
      initialTotal={current.total}
      initialArchivedCount={archived.total}
      pageQuery={query}
      pager={
        <Pager page={page} pageSize={PAGE_SIZE} total={current.total} basePath={`/${workspace.slug}/announcements`} noun="announcements" />
      }
    />
  );
}
