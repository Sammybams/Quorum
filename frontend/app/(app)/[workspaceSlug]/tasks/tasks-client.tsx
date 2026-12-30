"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useState } from "react";

import PeoplePicker, { type Person } from "@/components/meetings/people-picker";
import { apiPost } from "@/lib/api";
import { shortDay, taskStatus, words } from "@/lib/labels";
import { can, readSession } from "@/lib/session";

export type Task = {
  id: number;
  title: string;
  assigned_to_name?: string | null;
  due_date?: string | null;
  priority: string;
  status: string;
  mine: boolean;
  linked_module?: string | null;
  linked_id?: number | null;
};

const STATUSES = ["todo", "in_progress", "blocked", "done"];
const EMPTY = { title: "", due: "", priority: "medium" };

export default function TasksClient({
  workspace,
  tasks,
  told,
  pager,
}: {
  workspace: { id: number; slug: string; name: string };
  tasks: Task[];
  /** How people hear about a task, e.g. "in Quorum and by email from you@gmail.com" */
  told: string;
  pager: ReactNode;
}) {
  const router = useRouter();
  const [rows, setRows] = useState(tasks);
  const [canAssign, setCanAssign] = useState(false);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [owner, setOwner] = useState<Person[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => setRows(tasks), [tasks]);
  useEffect(() => setCanAssign(can(readSession(), workspace.slug, "tasks.assign")), [workspace.slug]);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const task = await apiPost<Task, object>(`/workspaces/${workspace.id}/tasks`, {
        title: form.title.trim(),
        assigned_to_member_id: owner[0]?.id ?? null,
        due_date: form.due || null,
        priority: form.priority,
      });
      setNotice(owner[0] && !task.mine ? `Task added. ${owner[0].name} has been told.` : "Task added.");
      setForm(EMPTY);
      setOwner([]);
      setAdding(false);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add the task.");
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(task: Task, status: string) {
    setError(null);
    setRows((now) => now.map((row) => (row.id === task.id ? { ...row, status } : row)));
    try {
      await apiPost(`/workspaces/${workspace.id}/tasks/${task.id}/status`, { status });
    } catch (err) {
      setRows((now) => now.map((row) => (row.id === task.id ? { ...row, status: task.status } : row)));
      setError(err instanceof Error ? err.message : "Unable to update the task.");
    }
  }

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <h1>Tasks</h1>
          <p>What&apos;s been agreed, who&apos;s doing it and when it&apos;s due.</p>
        </div>
        {canAssign && !adding ? (
          <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
            <span className="material-symbols-outlined" aria-hidden="true">
              add
            </span>
            New task
          </button>
        ) : null}
      </header>
      {notice ? <p className="status-note">{notice}</p> : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {adding ? (
        <article className="panel-card">
          <form className="form-stack task-form" onSubmit={add}>
            <label>
              What needs doing
              <input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} minLength={2} maxLength={180} required autoFocus />
            </label>
            <div className="action-item-owner">
              <span>Who&apos;s doing it</span>
              <PeoplePicker workspaceId={workspace.id} chosen={owner} onChange={setOwner} label="Who's doing it" single />
            </div>
            <div className="form-two">
              <label>
                <span>
                  Due <span className="label-optional">(optional)</span>
                </span>
                <input type="date" value={form.due} onChange={(event) => setForm({ ...form, due: event.target.value })} />
              </label>
              <label>
                Priority
                <span className="select-shell">
                  <select value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })}>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                  <span className="material-symbols-outlined" aria-hidden="true">
                    expand_more
                  </span>
                </span>
              </label>
            </div>
            {owner[0] ? <p className="muted-copy">{owner[0].name} is told {told}.</p> : null}
            <div className="form-actions">
              <button type="button" className="btn-ghost" onClick={() => setAdding(false)} disabled={busy}>
                Cancel
              </button>
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? "Adding…" : "Add task"}
              </button>
            </div>
          </form>
        </article>
      ) : null}
      <article className="panel-card">
        {rows.length === 0 ? (
          <div className="empty-state">
            <span className="material-symbols-outlined" aria-hidden="true">
              checklist
            </span>
            <h2>No tasks yet</h2>
            <p>Action items from meetings show up here too.</p>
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
                {rows.map((task) => {
                  const status = taskStatus(task.status);
                  const now = status.label === "To do" ? "todo" : status.label === "Done" ? "done" : task.status;
                  return (
                    <tr key={task.id}>
                      <td>
                        {task.title}
                        {task.linked_module === "meeting" && task.linked_id ? (
                          <Link className="task-source" href={`/${workspace.slug}/meetings/${task.linked_id}`}>
                            From a meeting
                          </Link>
                        ) : null}
                      </td>
                      <td>{task.mine ? "You" : task.assigned_to_name || "Nobody yet"}</td>
                      <td>{shortDay(task.due_date) || "No date"}</td>
                      <td>{words(task.priority)}</td>
                      <td>
                        {(task.mine || canAssign) && STATUSES.includes(now) ? (
                          <span className="select-shell task-status">
                            <select value={now} aria-label={`Status of ${task.title}`} onChange={(event) => setStatus(task, event.target.value)}>
                              {STATUSES.map((value) => (
                                <option key={value} value={value}>
                                  {taskStatus(value).label}
                                </option>
                              ))}
                            </select>
                            <span className="material-symbols-outlined" aria-hidden="true">
                              expand_more
                            </span>
                          </span>
                        ) : (
                          <span className={`status-pill plain ${status.tone}`}>{status.label}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {pager}
      </article>
    </section>
  );
}
