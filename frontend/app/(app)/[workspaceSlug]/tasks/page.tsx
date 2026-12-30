import Pager from "@/components/pager";
import type { MeetingTools } from "@/lib/meeting";
import { pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";

import TasksClient, { type Task } from "./tasks-client";

type Workspace = { id: number; slug: string; name: string };
export default async function TasksPage(
  props: {
    params: Promise<{ workspaceSlug: string }>;
    searchParams?: Promise<Record<string, string | string[] | undefined>>;
  }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const page = pageNumber(searchParams);
  const tasksPage = await serverApiGet<Page<Task>>(`/workspaces/${workspace.id}/tasks?${pageQuery(page)}`);
  // Only for a line saying who emails come from, so the page works without it.
  const tools = await serverApiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`).catch(() => null);

  return (
    <TasksClient
      workspace={workspace}
      tasks={tasksPage.items}
      told={tools?.email_invites ? `in Quorum and by email from ${tools.email_from || "Quorum"}` : "in Quorum"}
      pager={<Pager page={page} pageSize={PAGE_SIZE} total={tasksPage.total} basePath={`/${workspace.slug}/tasks`} noun="tasks" />}
    />
  );
}
