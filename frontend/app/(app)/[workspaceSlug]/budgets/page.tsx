"use client";

import { FormEvent, useCallback, useEffect, useState, use } from "react";

import { SkeletonLines } from "@/components/skeleton";
import { apiDelete, apiDownload, apiGet, apiPatch, apiPost } from "@/lib/api";
import type { Page } from "@/lib/paging";
import { usePageFailure } from "@/lib/use-page-failure";

type Workspace = { id: number; slug: string; name: string };
type BudgetStatus = "draft" | "active" | "closed";
type Budget = {
  id: number;
  name: string;
  status: BudgetStatus;
  planned_total: number;
  actual_total: number;
  period_label?: string | null;
  description?: string | null;
};
type BudgetLine = { id: number; name: string; planned_amount: number; actual_amount: number; notes?: string | null };
type BudgetDetail = Budget & { lines: BudgetLine[] };
type SpendEntry = { id: number; amount: number; notes?: string | null; spent_at?: string | null; created_at: string };

const STATUS_LABELS: Record<BudgetStatus, string> = { draft: "Draft", active: "Active", closed: "Closed" };

function naira(value: number) {
  return `NGN ${Math.round(value).toLocaleString("en-NG")}`;
}

function percent(actual: number, planned: number) {
  return planned > 0 ? Math.round((actual / planned) * 100) : 0;
}

function ProgressBar({ actual, planned }: { actual: number; planned: number }) {
  const pct = percent(actual, planned);
  return (
    <div className={`budget-progress ${pct > 100 ? "is-over" : pct >= 85 ? "is-near" : ""}`} aria-label={`${pct}% of planned spent`}>
      <span style={{ width: `${Math.min(pct, 100)}%` }} />
    </div>
  );
}

export default function BudgetsPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = use(props.params);
  const failPage = usePageFailure();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const [budgetTotal, setBudgetTotal] = useState(0);
  const [selected, setSelected] = useState<BudgetDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New budget
  const [showNewBudget, setShowNewBudget] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPeriod, setNewPeriod] = useState("");

  // Edit budget details
  const [editingBudget, setEditingBudget] = useState(false);
  const [budgetForm, setBudgetForm] = useState({ name: "", period_label: "", description: "" });

  // Lines
  const [newLine, setNewLine] = useState({ name: "", planned: "", notes: "" });
  const [editingLineId, setEditingLineId] = useState<number | null>(null);
  const [lineForm, setLineForm] = useState({ name: "", planned: "", notes: "" });
  const [spend, setSpend] = useState<Record<number, { amount: string; note: string }>>({});

  // Spend history
  const [historyLineId, setHistoryLineId] = useState<number | null>(null);
  const [history, setHistory] = useState<SpendEntry[]>([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [editingEntryId, setEditingEntryId] = useState<number | null>(null);
  const [entryAmount, setEntryAmount] = useState("");

  const base = workspace ? `/workspaces/${workspace.id}/budgets` : "";

  const refresh = useCallback(
    async (workspaceId: number, budgetId?: number | null) => {
      const page = await apiGet<Page<Budget>>(`/workspaces/${workspaceId}/budgets`);
      const list = page.items;
      setBudgets(list);
      setBudgetTotal(page.total);
      const targetId = budgetId ?? list[0]?.id;
      setSelected(targetId ? await apiGet<BudgetDetail>(`/workspaces/${workspaceId}/budgets/${targetId}`) : null);
    },
    [],
  );

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
        setWorkspace(found);
        await refresh(found.id);
      } catch (err) {
        failPage(err);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [params.workspaceSlug, refresh, failPage]);

  async function run(action: () => Promise<void>, success?: string) {
    setWorking(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      if (success) setNotice(success);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setWorking(false);
    }
  }

  async function loadHistory(lineId: number) {
    if (!selected) return;
    const page = await apiGet<Page<SpendEntry>>(`${base}/${selected.id}/lines/${lineId}/expenditures`);
    setHistory(page.items);
    setHistoryTotal(page.total);
  }

  function loadMoreHistory(lineId: number) {
    if (!selected) return;
    const budgetId = selected.id;
    run(async () => {
      const page = await apiGet<Page<SpendEntry>>(`${base}/${budgetId}/lines/${lineId}/expenditures?offset=${history.length}`);
      setHistory((current) => {
        const seen = new Set(current.map((entry) => entry.id));
        return [...current, ...page.items.filter((entry) => !seen.has(entry.id))];
      });
      setHistoryTotal(page.total);
    });
  }

  function loadMoreBudgets() {
    if (!workspace) return;
    const workspaceId = workspace.id;
    run(async () => {
      const page = await apiGet<Page<Budget>>(`/workspaces/${workspaceId}/budgets?offset=${budgets.length}`);
      setBudgets((current) => {
        const seen = new Set(current.map((budget) => budget.id));
        return [...current, ...page.items.filter((budget) => !seen.has(budget.id))];
      });
      setBudgetTotal(page.total);
    });
  }

  function selectBudget(budgetId: number) {
    if (!workspace) return;
    setEditingBudget(false);
    setEditingLineId(null);
    setHistoryLineId(null);
    run(() => refresh(workspace.id, budgetId));
  }

  function createBudget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace) return;
    run(async () => {
      const budget = await apiPost<Budget, { name: string; period_label?: string }>(base, {
        name: newName.trim(),
        period_label: newPeriod.trim() || undefined,
      });
      setNewName("");
      setNewPeriod("");
      setShowNewBudget(false);
      await refresh(workspace.id, budget.id);
    }, "Budget created. Add its lines below.");
  }

  function startEditBudget() {
    if (!selected) return;
    setBudgetForm({ name: selected.name, period_label: selected.period_label || "", description: selected.description || "" });
    setEditingBudget(true);
  }

  function saveBudget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !selected) return;
    run(async () => {
      await apiPatch(`${base}/${selected.id}`, {
        name: budgetForm.name.trim(),
        period_label: budgetForm.period_label.trim() || null,
        description: budgetForm.description.trim() || null,
      });
      setEditingBudget(false);
      await refresh(workspace.id, selected.id);
    }, "Budget updated.");
  }

  function changeStatus(status: BudgetStatus) {
    if (!workspace || !selected) return;
    run(async () => {
      await apiPatch(`${base}/${selected.id}`, { status });
      await refresh(workspace.id, selected.id);
    }, `Budget marked ${STATUS_LABELS[status].toLowerCase()}.`);
  }

  function deleteBudget() {
    if (!workspace || !selected) return;
    if (!window.confirm(`Delete "${selected.name}" and all its lines and spend entries? This can't be undone.`)) return;
    run(async () => {
      await apiDelete(`${base}/${selected.id}`);
      await refresh(workspace.id);
    }, "Budget deleted.");
  }

  function addLine(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspace || !selected) return;
    run(async () => {
      await apiPost(`${base}/${selected.id}/lines`, {
        name: newLine.name.trim(),
        planned_amount: Number(newLine.planned),
        notes: newLine.notes.trim() || undefined,
      });
      setNewLine({ name: "", planned: "", notes: "" });
      await refresh(workspace.id, selected.id);
    });
  }

  function startEditLine(line: BudgetLine) {
    setEditingLineId(line.id);
    setLineForm({ name: line.name, planned: String(line.planned_amount), notes: line.notes || "" });
  }

  function saveLine(lineId: number) {
    if (!workspace || !selected) return;
    run(async () => {
      await apiPatch(`${base}/${selected.id}/lines/${lineId}`, {
        name: lineForm.name.trim(),
        planned_amount: Number(lineForm.planned),
        notes: lineForm.notes.trim() || null,
      });
      setEditingLineId(null);
      await refresh(workspace.id, selected.id);
    }, "Line updated.");
  }

  function deleteLine(line: BudgetLine) {
    if (!workspace || !selected) return;
    if (!window.confirm(`Delete "${line.name}" and its spend entries?`)) return;
    run(async () => {
      await apiDelete(`${base}/${selected.id}/lines/${line.id}`);
      if (historyLineId === line.id) setHistoryLineId(null);
      await refresh(workspace.id, selected.id);
    }, "Line deleted.");
  }

  function logSpend(event: FormEvent<HTMLFormElement>, lineId: number) {
    event.preventDefault();
    if (!workspace || !selected) return;
    const entry = spend[lineId];
    const amount = Number(entry?.amount || 0);
    if (!amount) return;
    run(async () => {
      await apiPost(`${base}/${selected.id}/lines/${lineId}/expenditures`, {
        amount,
        notes: entry?.note.trim() || undefined,
      });
      setSpend((current) => ({ ...current, [lineId]: { amount: "", note: "" } }));
      await refresh(workspace.id, selected.id);
      if (historyLineId === lineId) await loadHistory(lineId);
    }, "Spend logged.");
  }

  function toggleHistory(lineId: number) {
    if (historyLineId === lineId) {
      setHistoryLineId(null);
      return;
    }
    setHistoryLineId(lineId);
    setEditingEntryId(null);
    setHistory([]);
    setHistoryTotal(0);
    run(() => loadHistory(lineId));
  }

  function saveEntry(lineId: number, entryId: number) {
    if (!workspace || !selected) return;
    run(async () => {
      await apiPatch(`${base}/${selected.id}/lines/${lineId}/expenditures/${entryId}`, { amount: Number(entryAmount) });
      setEditingEntryId(null);
      await refresh(workspace.id, selected.id);
      await loadHistory(lineId);
    }, "Spend entry corrected.");
  }

  function deleteEntry(lineId: number, entry: SpendEntry) {
    if (!workspace || !selected) return;
    if (!window.confirm(`Remove this ${naira(entry.amount)} spend entry?`)) return;
    run(async () => {
      await apiDelete(`${base}/${selected.id}/lines/${lineId}/expenditures/${entry.id}`);
      await refresh(workspace.id, selected.id);
      await loadHistory(lineId);
    }, "Spend entry removed.");
  }

  const remaining = selected ? selected.planned_total - selected.actual_total : 0;

  return (
    <section className="page-stack budgets-page">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Budgets</p>
          <h1>Budget planner</h1>
          <p>Plan each budget line, log spending as it happens, and correct entries when needed.</p>
        </div>
        <button type="button" className="btn-primary" onClick={() => setShowNewBudget((open) => !open)}>
          <span className="material-symbols-outlined" aria-hidden="true">
            add
          </span>
          New budget
        </button>
      </header>

      {notice ? <p className="status-note">{notice}</p> : null}
      {error ? <p className="form-error">{error}</p> : null}

      {showNewBudget ? (
        <form className="panel-card budget-inline-form" onSubmit={createBudget}>
          <label>
            Budget name
            <input value={newName} onChange={(event) => setNewName(event.target.value)} placeholder="e.g. Sports Week 2026" required minLength={2} />
          </label>
          <label>
            Period
            <input value={newPeriod} onChange={(event) => setNewPeriod(event.target.value)} placeholder="e.g. 2026 Session / Q2" />
          </label>
          <div className="budget-inline-actions">
            <button type="button" className="btn-ghost" onClick={() => setShowNewBudget(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={working}>
              Create budget
            </button>
          </div>
        </form>
      ) : null}

      {loading ? (
        <article className="panel-card">
          <SkeletonLines lines={5} label="Loading budgets" />
        </article>
      ) : budgets.length === 0 ? (
        <article className="panel-card empty-state">
          <span className="material-symbols-outlined" aria-hidden="true">
            account_balance
          </span>
          <h2>No budgets yet</h2>
          <p>Create a budget for an event or a session, then add its lines.</p>
        </article>
      ) : (
        <div className="budget-layout">
          <aside className="panel-card budget-list">
            <p className="eyebrow">Budgets</p>
            {budgets.map((budget) => (
              <button
                key={budget.id}
                type="button"
                className={`budget-list-item ${selected?.id === budget.id ? "active" : ""}`}
                onClick={() => selectBudget(budget.id)}
              >
                <span className="budget-list-top">
                  <strong>{budget.name}</strong>
                  <span className={`budget-status is-${budget.status}`}>{STATUS_LABELS[budget.status] || budget.status}</span>
                </span>
                <small>{budget.period_label || "No period set"}</small>
                <ProgressBar actual={budget.actual_total} planned={budget.planned_total} />
                <small>
                  {naira(budget.actual_total)} of {naira(budget.planned_total)}
                </small>
              </button>
            ))}
            {budgets.length < budgetTotal ? (
              <button type="button" className="btn-ghost" onClick={loadMoreBudgets} disabled={working}>
                Show more budgets ({budgetTotal - budgets.length} more)
              </button>
            ) : null}
          </aside>

          {selected ? (
            <div className="budget-main">
              <article className="panel-card">
                {editingBudget ? (
                  <form className="form-stack" onSubmit={saveBudget}>
                    <div className="form-two">
                      <label>
                        Budget name
                        <input value={budgetForm.name} onChange={(event) => setBudgetForm({ ...budgetForm, name: event.target.value })} required minLength={2} />
                      </label>
                      <label>
                        Period
                        <input value={budgetForm.period_label} onChange={(event) => setBudgetForm({ ...budgetForm, period_label: event.target.value })} />
                      </label>
                    </div>
                    <label>
                      Description
                      <textarea rows={3} value={budgetForm.description} onChange={(event) => setBudgetForm({ ...budgetForm, description: event.target.value })} />
                    </label>
                    <div className="budget-inline-actions">
                      <button type="button" className="btn-ghost" onClick={() => setEditingBudget(false)}>
                        Cancel
                      </button>
                      <button type="submit" className="btn-primary" disabled={working}>
                        Save changes
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="budget-head">
                      <div>
                        <p className="eyebrow">{selected.period_label || "Budget"}</p>
                        <h2>{selected.name}</h2>
                        {selected.description ? <p className="muted-copy">{selected.description}</p> : null}
                      </div>
                      <div className="budget-head-actions">
                        <label className="budget-status-select">
                          <span className="sr-only">Status</span>
                          <select aria-label="Budget status" value={selected.status} onChange={(event) => changeStatus(event.target.value as BudgetStatus)} disabled={working}>
                            <option value="draft">Draft</option>
                            <option value="active">Active</option>
                            <option value="closed">Closed</option>
                          </select>
                        </label>
                        <button type="button" className="btn-secondary" onClick={startEditBudget}>
                          <span className="material-symbols-outlined" aria-hidden="true">
                            edit
                          </span>
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() =>
                            apiDownload(
                              `${base}/${selected.id}/export`,
                              `${selected.name.toLowerCase().replace(/\s+/g, "-")}-budget.csv`,
                            ).catch((err) => setError(err instanceof Error ? err.message : "Export failed."))
                          }
                        >
                          <span className="material-symbols-outlined" aria-hidden="true">
                            download
                          </span>
                          CSV
                        </button>
                        <button type="button" className="btn-ghost budget-danger" onClick={deleteBudget} aria-label="Delete budget">
                          <span className="material-symbols-outlined" aria-hidden="true">
                            delete
                          </span>
                        </button>
                      </div>
                    </div>
                    <div className="budget-summary">
                      <div>
                        <span>Planned</span>
                        <strong>{naira(selected.planned_total)}</strong>
                      </div>
                      <div>
                        <span>Spent</span>
                        <strong>{naira(selected.actual_total)}</strong>
                      </div>
                      <div>
                        <span>{remaining < 0 ? "Over budget" : "Remaining"}</span>
                        <strong className={remaining < 0 ? "is-over" : ""}>{naira(Math.abs(remaining))}</strong>
                      </div>
                    </div>
                    <ProgressBar actual={selected.actual_total} planned={selected.planned_total} />
                  </>
                )}
              </article>

              <article className="panel-card">
                <div className="card-head compact">
                  <h2>Budget lines</h2>
                  <span className="muted-copy">{selected.lines.length} lines</span>
                </div>

                {selected.lines.length === 0 ? <p className="muted-copy">No lines yet. Add the first one below.</p> : null}

                <div className="budget-lines">
                  {selected.lines.map((line) => {
                    const lineRemaining = line.planned_amount - line.actual_amount;
                    return (
                      <div key={line.id} className="budget-line">
                        {editingLineId === line.id ? (
                          <div className="budget-line-edit">
                            <input value={lineForm.name} onChange={(event) => setLineForm({ ...lineForm, name: event.target.value })} aria-label="Line name" />
                            <input
                              type="number"
                              min="1"
                              value={lineForm.planned}
                              onChange={(event) => setLineForm({ ...lineForm, planned: event.target.value })}
                              aria-label="Planned amount"
                            />
                            <input value={lineForm.notes} onChange={(event) => setLineForm({ ...lineForm, notes: event.target.value })} placeholder="Notes" aria-label="Notes" />
                            <div className="budget-inline-actions">
                              <button type="button" className="btn-ghost" onClick={() => setEditingLineId(null)}>
                                Cancel
                              </button>
                              <button type="button" className="btn-primary" onClick={() => saveLine(line.id)} disabled={working || !lineForm.name.trim() || !Number(lineForm.planned)}>
                                Save
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div className="budget-line-row">
                            <div className="budget-line-name">
                              <strong>{line.name}</strong>
                              {line.notes ? <small>{line.notes}</small> : null}
                            </div>
                            <div className="budget-line-figures">
                              <span>
                                {naira(line.actual_amount)} <small>of {naira(line.planned_amount)}</small>
                              </span>
                              <ProgressBar actual={line.actual_amount} planned={line.planned_amount} />
                              <small className={lineRemaining < 0 ? "is-over" : ""}>
                                {lineRemaining < 0 ? `${naira(-lineRemaining)} over` : `${naira(lineRemaining)} left`}
                              </small>
                            </div>
                            <div className="budget-line-actions">
                              <button type="button" className="icon-btn" onClick={() => toggleHistory(line.id)} aria-label={`Spend history for ${line.name}`} title="Spend history">
                                <span className="material-symbols-outlined" aria-hidden="true">
                                  {historyLineId === line.id ? "expand_less" : "history"}
                                </span>
                              </button>
                              <button type="button" className="icon-btn" onClick={() => startEditLine(line)} aria-label={`Edit ${line.name}`} title="Edit line">
                                <span className="material-symbols-outlined" aria-hidden="true">
                                  edit
                                </span>
                              </button>
                              <button type="button" className="icon-btn budget-danger" onClick={() => deleteLine(line)} aria-label={`Delete ${line.name}`} title="Delete line">
                                <span className="material-symbols-outlined" aria-hidden="true">
                                  delete
                                </span>
                              </button>
                            </div>
                            <form className="budget-spend-form" onSubmit={(event) => logSpend(event, line.id)}>
                              <label className="budget-spend-amount">
                                <span>NGN</span>
                                <input
                                  type="number"
                                  min="1"
                                  inputMode="decimal"
                                  placeholder="Amount spent"
                                  value={spend[line.id]?.amount || ""}
                                  onChange={(event) => setSpend({ ...spend, [line.id]: { amount: event.target.value, note: spend[line.id]?.note || "" } })}
                                  aria-label={`Amount spent on ${line.name}`}
                                />
                              </label>
                              <input
                                className="budget-spend-note"
                                placeholder="What was it for? e.g. Bus hire (optional)"
                                value={spend[line.id]?.note || ""}
                                onChange={(event) => setSpend({ ...spend, [line.id]: { amount: spend[line.id]?.amount || "", note: event.target.value } })}
                                aria-label={`What the spend on ${line.name} was for (optional)`}
                              />
                              <button type="submit" className="btn-secondary" disabled={working || !Number(spend[line.id]?.amount)}>
                                <span className="material-symbols-outlined" aria-hidden="true">
                                  add
                                </span>
                                Log spend
                              </button>
                            </form>
                          </div>
                        )}

                        {historyLineId === line.id ? (
                          <div className="budget-history">
                            <p className="eyebrow">Spend history</p>
                            {history.length === 0 ? (
                              <p className="muted-copy">No spend logged on this line yet.</p>
                            ) : (
                              <ul>
                                {history.map((entry) => (
                                  <li key={entry.id}>
                                    {editingEntryId === entry.id ? (
                                      <>
                                        <input type="number" min="1" value={entryAmount} onChange={(event) => setEntryAmount(event.target.value)} aria-label="Corrected amount" />
                                        <span className="budget-inline-actions">
                                          <button type="button" className="btn-ghost" onClick={() => setEditingEntryId(null)}>
                                            Cancel
                                          </button>
                                          <button type="button" className="btn-primary" onClick={() => saveEntry(line.id, entry.id)} disabled={working || !Number(entryAmount)}>
                                            Save
                                          </button>
                                        </span>
                                      </>
                                    ) : (
                                      <>
                                        <span className="budget-history-main">
                                          <strong>{naira(entry.amount)}</strong>
                                          <small>
                                            {entry.notes || "No note"} ·{" "}
                                            {new Date(entry.created_at.endsWith("Z") ? entry.created_at : `${entry.created_at}Z`).toLocaleDateString("en-GB", {
                                              day: "numeric",
                                              month: "short",
                                              year: "numeric",
                                            })}
                                          </small>
                                        </span>
                                        <span className="budget-line-actions">
                                          <button
                                            type="button"
                                            className="icon-btn"
                                            onClick={() => {
                                              setEditingEntryId(entry.id);
                                              setEntryAmount(String(entry.amount));
                                            }}
                                            aria-label="Correct amount"
                                            title="Correct amount"
                                          >
                                            <span className="material-symbols-outlined" aria-hidden="true">
                                              edit
                                            </span>
                                          </button>
                                          <button type="button" className="icon-btn budget-danger" onClick={() => deleteEntry(line.id, entry)} aria-label="Remove entry" title="Remove entry">
                                            <span className="material-symbols-outlined" aria-hidden="true">
                                              delete
                                            </span>
                                          </button>
                                        </span>
                                      </>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            )}
                            {history.length < historyTotal ? (
                              <button type="button" className="btn-ghost" onClick={() => loadMoreHistory(line.id)} disabled={working}>
                                Show older entries ({historyTotal - history.length} more)
                              </button>
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>

                <form className="budget-add-line" onSubmit={addLine}>
                  <p className="eyebrow">Add a line</p>
                  <div className="budget-add-line-fields">
                    <input value={newLine.name} onChange={(event) => setNewLine({ ...newLine, name: event.target.value })} placeholder="Line item, e.g. Venue hire" required minLength={2} aria-label="Line item" />
                    <input type="number" min="1" value={newLine.planned} onChange={(event) => setNewLine({ ...newLine, planned: event.target.value })} placeholder="Planned amount" required aria-label="Planned amount" />
                    <input value={newLine.notes} onChange={(event) => setNewLine({ ...newLine, notes: event.target.value })} placeholder="Notes (optional)" aria-label="Notes" />
                    <button type="submit" className="btn-primary" disabled={working}>
                      Add line
                    </button>
                  </div>
                </form>
              </article>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
