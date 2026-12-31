"use client";

import { useCallback, useLayoutEffect, useState } from "react";

import { apiGet, apiPost } from "@/lib/api";
import { formatDeadline } from "@/lib/api/public-dues";
import { pageQuery, type Page } from "@/lib/paging";
import { can, readSession } from "@/lib/session";

import DuesForm, { type DuesValues } from "./dues-form";
import DuesPanel, { type DuesAbilities } from "./dues-panel";
import { duesState, LEDGER_PAGE_SIZE, naira, type DuesCycle, type DuesPayment, type DuesSummary, type PayoutStatus } from "./dues-shared";

type Workspace = { id: number; slug: string; name: string };
function titleCase(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export default function DuesClient({
  workspace,
  initialCycles,
  initialSummary,
  initialPayments,
  payouts,
  initialOpenId,
}: {
  workspace: Workspace;
  initialCycles: DuesCycle[];
  initialSummary: DuesSummary;
  initialPayments: Page<DuesPayment>;
  payouts: PayoutStatus;
  /** Dues to open straight away, from ?open= in the address. */
  initialOpenId: number | null;
}) {
  const [cycles, setCycles] = useState(initialCycles);
  const [summary, setSummary] = useState(initialSummary);
  const [ledger, setLedger] = useState(initialPayments);
  const [openId, setOpenId] = useState<number | null>(initialOpenId);
  const [allowed, setAllowed] = useState<DuesAbilities>({ manage: false, confirm: false, record: false, announce: false });
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const open = cycles.find((cycle) => cycle.id === openId) || null;
  const memberCount = summary.member_count;
  const ledgerPage = Math.floor(ledger.offset / LEDGER_PAGE_SIZE) + 1;
  const ledgerPages = Math.max(1, Math.ceil(ledger.total / LEDGER_PAGE_SIZE));

  // Before the page is drawn, so the buttons don't appear a moment after everything else.
  useLayoutEffect(() => {
    const session = readSession();
    const has = (permission: string) => can(session, workspace.slug, permission);
    const manage = has("dues.manage");
    const confirm = has("dues.confirm_payment");
    setAllowed({ manage, confirm, record: manage && confirm, announce: has("announcements.publish") });
  }, [workspace.slug]);

  // Keep the open dues in the address, so it can be shared and survives a refresh.
  const openDues = useCallback((id: number | null) => {
    setOpenId(id);
    window.history.replaceState(null, "", id === null ? window.location.pathname : `${window.location.pathname}?open=${id}`);
  }, []);
  const closePanel = useCallback(() => openDues(null), [openDues]);

  function statsFor(cycle: DuesCycle) {
    return (
      summary.cycles.find((item) => item.cycle_id === cycle.id) ?? {
        cycle_id: cycle.id,
        paid_members: 0,
        pending_members: 0,
        collected: 0,
        expected: cycle.amount * memberCount,
      }
    );
  }

  async function loadLedger(page: number) {
    setLedger(await apiGet<Page<DuesPayment>>(`/workspaces/${workspace.id}/dues-payments?${pageQuery(page, {}, LEDGER_PAGE_SIZE)}`));
  }

  /** After a payment changes, re-read the totals and the ledger page in view. */
  async function refreshTotals() {
    const [nextSummary] = await Promise.all([
      apiGet<DuesSummary>(`/workspaces/${workspace.id}/dues-cycles/summary`),
      loadLedger(ledgerPage),
    ]);
    setSummary(nextSummary);
  }

  async function run(action: () => Promise<void>) {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }

  function createDues(values: DuesValues) {
    run(async () => {
      const cycle = await apiPost<DuesCycle, DuesValues>(`/workspaces/${workspace.id}/dues-cycles`, values);
      setCycles((current) => [cycle, ...current]);
      setSummary((current) => ({
        ...current,
        cycles: [{ cycle_id: cycle.id, paid_members: 0, pending_members: 0, collected: 0, expected: cycle.amount * current.member_count }, ...current.cycles],
      }));
      setCreating(false);
      openDues(cycle.id); // it says how members pay, which is the next step
    });
  }

  function confirmPayment(paymentId: number) {
    run(async () => {
      await apiPost<DuesPayment, Record<string, never>>(`/workspaces/${workspace.id}/dues-payments/${paymentId}/confirm`, {});
      await refreshTotals();
      setNotice("Payment confirmed.");
    });
  }

  return (
    <section className="page-stack dues-page">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Dues</p>
          <h1>Dues collection</h1>
          <p>Set what each member pays, share how to pay, and see who has paid. You can collect several at once.</p>
        </div>
        {allowed.manage ? (
          <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
            <span className="material-symbols-outlined" aria-hidden="true">
              add
            </span>
            New dues
          </button>
        ) : null}
      </header>

      {notice ? <p className="status-note">{notice}</p> : null}
      {error ? <p className="form-error">{error}</p> : null}

      <section className="metrics-grid">
        <article className="metric-card primary">
          <span className="material-symbols-outlined" aria-hidden="true">
            payments
          </span>
          <small>Total collected</small>
          <strong>{naira(summary.total_collected)}</strong>
        </article>
        <article className="metric-card">
          <span className="material-symbols-outlined" aria-hidden="true">
            receipt_long
          </span>
          <small>Open dues</small>
          <strong>{cycles.filter((cycle) => !cycle.closed_at).length}</strong>
          <p>{cycles.length} in total</p>
        </article>
        <article className="metric-card">
          <span className="material-symbols-outlined" aria-hidden="true">
            pending_actions
          </span>
          <small>Pending review</small>
          <strong>{summary.pending_payments}</strong>
          <p>Waiting for confirmation</p>
        </article>
        <article className="metric-card">
          <span className="material-symbols-outlined" aria-hidden="true">
            check_circle
          </span>
          <small>Confirmed</small>
          <strong>{summary.paid_payments}</strong>
          <p>Payments confirmed</p>
        </article>
      </section>

      {cycles.length === 0 ? (
        <article className="panel-card empty-state">
          <span className="material-symbols-outlined" aria-hidden="true">
            receipt_long
          </span>
          <h2>No dues yet</h2>
          <p>For example, &quot;2026 Session Dues, NGN 3,500&quot;. Everyone on your Members page is added for you.</p>
          {allowed.manage ? (
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
              Create dues
            </button>
          ) : null}
        </article>
      ) : (
        <section className="dues-cycles">
          {cycles.map((cycle) => {
            const stats = statsFor(cycle);
            const pct = memberCount ? Math.min(100, Math.round((stats.paid_members / memberCount) * 100)) : 0;
            const state = duesState(cycle);
            return (
              <button key={cycle.id} type="button" className="dues-cycle-card" onClick={() => openDues(cycle.id)} aria-haspopup="dialog">
                <span className="dues-cycle-top">
                  <span>
                    <strong className="dues-cycle-name">{cycle.name}</strong>
                    <span className="dues-cycle-terms">
                      {naira(cycle.amount)} per member{cycle.deadline ? ` · due ${formatDeadline(cycle.deadline)}` : ""}
                    </span>
                  </span>
                  <span className={`status-pill plain ${state.tone}`}>{state.label}</span>
                </span>
                <span className="budget-progress">
                  <span style={{ width: `${pct}%` }} />
                </span>
                <span className="dues-cycle-stats">
                  <span>
                    <strong>{stats.paid_members}</strong> of {memberCount} members paid
                  </span>
                  <span>
                    {naira(stats.collected)} of {naira(stats.expected)}
                  </span>
                </span>
                <span className="dues-cycle-open">
                  View details
                  <span className="material-symbols-outlined" aria-hidden="true">
                    chevron_right
                  </span>
                </span>
              </button>
            );
          })}
        </section>
      )}

      <article className="panel-card">
        <div className="card-head">
          <h2>Payment ledger</h2>
          <span className="status-pill">{ledger.total} records</span>
        </div>
        {ledger.total === 0 ? (
          <div className="empty-block">
            <span className="material-symbols-outlined" aria-hidden="true">
              account_balance_wallet
            </span>
            <h3>No payments yet</h3>
            <p>Payments you record or confirm will appear here.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Member</th>
                  <th>Dues</th>
                  <th>Amount</th>
                  <th>Method</th>
                  <th>Reference</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {ledger.items.map((payment) => (
                  <tr key={payment.id}>
                    <td>{payment.member_name || "No member linked"}</td>
                    <td>{cycles.find((cycle) => cycle.id === payment.cycle_id)?.name || "-"}</td>
                    <td>{naira(payment.amount)}</td>
                    <td>{titleCase(payment.method)}</td>
                    <td>{payment.gateway_ref || "-"}</td>
                    <td>
                      <span className={`status-pill ${payment.status === "paid" ? "ok" : "pending"}`}>{titleCase(payment.status)}</span>
                    </td>
                    <td>
                      {payment.status === "paid" || !allowed.confirm ? (
                        "-"
                      ) : (
                        <button type="button" className="btn-secondary" disabled={loading} onClick={() => confirmPayment(payment.id)}>
                          Confirm
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {ledger.total > LEDGER_PAGE_SIZE ? (
          <nav className="pager" aria-label="Payment ledger pages">
            <span>
              Showing {ledger.offset + 1}–{Math.min(ledger.total, ledger.offset + ledger.items.length)} of {ledger.total} payments
            </span>
            <div className="pager-links">
              {ledgerPage > 1 ? (
                <button type="button" className="btn-ghost" onClick={() => run(() => loadLedger(ledgerPage - 1))} disabled={loading}>
                  <span className="material-symbols-outlined" aria-hidden="true">chevron_left</span>
                  Previous
                </button>
              ) : null}
              <span className="pager-count">
                Page {ledgerPage} of {ledgerPages}
              </span>
              {ledgerPage < ledgerPages ? (
                <button type="button" className="btn-ghost" onClick={() => run(() => loadLedger(ledgerPage + 1))} disabled={loading}>
                  Next
                  <span className="material-symbols-outlined" aria-hidden="true">chevron_right</span>
                </button>
              ) : null}
            </div>
          </nav>
        ) : null}
      </article>

      {creating ? (
        <div className="modal-backdrop" role="presentation" onClick={() => setCreating(false)}>
          <section className="modal-card" role="dialog" aria-modal="true" aria-label="New dues" onClick={(event) => event.stopPropagation()}>
            <div className="card-head compact">
              <h2>New dues</h2>
              <button type="button" className="icon-button" aria-label="Close window" onClick={() => setCreating(false)}>
                <span className="material-symbols-outlined" aria-hidden="true">
                  close
                </span>
              </button>
            </div>
            {error ? <p className="form-error" role="alert">{error}</p> : null}
            <DuesForm memberCount={memberCount} busy={loading} onSave={createDues} onCancel={() => setCreating(false)} />
          </section>
        </div>
      ) : null}

      {open ? (
        <DuesPanel
          key={open.id}
          workspace={workspace}
          dues={open}
          stats={statsFor(open)}
          memberCount={memberCount}
          payouts={payouts}
          allowed={allowed}
          isNewest={cycles[0]?.id === open.id}
          onChanged={(updated) => setCycles((current) => current.map((cycle) => (cycle.id === updated.id ? updated : cycle)))}
          onPaid={refreshTotals}
          onClose={closePanel}
        />
      ) : null}
    </section>
  );
}
