import Pager from "@/components/pager";
import { shortDay, taskStatus, words } from "@/lib/labels";
import { pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";

type Workspace = { id: number; slug: string; name: string };
type Task = {
  id: number;
  title: string;
  assigned_to_name?: string | null;
  due_date?: string | null;
  priority: string;
  status: string;
};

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
  const tasks = tasksPage.items;

  return (
    <section className="page-stack">
      <header className="page-head">
        <p className="eyebrow">Tasks</p>
        <h1>Workspace tasks</h1>
        <p>{workspace.name}</p>
      </header>
      <article className="panel-card">
        {tasks.length === 0 ? (
          <div className="empty-state">
            <span className="material-symbols-outlined" aria-hidden="true">
              checklist
            </span>
            <h2>No tasks yet</h2>
            <p>Tasks will appear here, including meeting action items as you start using the module.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Assigned</th>
                  <th>Due</th>
                  <th>Priority</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((task) => (
                  <tr key={task.id}>
                    <td>{task.title}</td>
                    <td>{task.assigned_to_name || "Nobody yet"}</td>
                    <td>{shortDay(task.due_date) || "No date"}</td>
                    <td>{words(task.priority)}</td>
                    <td>
                      <span className={`status-pill plain ${taskStatus(task.status).tone}`}>{taskStatus(task.status).label}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager page={page} pageSize={PAGE_SIZE} total={tasksPage.total} basePath={`/${workspace.slug}/tasks`} noun="tasks" />
      </article>
    </section>
  );
}
