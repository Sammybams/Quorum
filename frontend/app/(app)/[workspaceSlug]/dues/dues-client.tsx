"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import QRCodeDownload from "@/components/QRCodeDownload";
import { SkeletonLines } from "@/components/skeleton";
import { apiGet, apiPost } from "@/lib/api";
import { appOrigin, duesPayPath } from "@/lib/app-url";
import { PAGE_SIZE, pageQuery, type Page } from "@/lib/paging";

import { LEDGER_PAGE_SIZE, type DuesCycle, type DuesPayment, type DuesSummary, type PayoutStatus } from "./dues-shared";

type Workspace = { id: number; slug: string; name: string };
type MemberStatus = "paid" | "pending" | "unpaid";
type RosterEntry = { member_id: number; full_name: string; email?: string | null; status: MemberStatus; pending_payment_id?: number | null; is_former?: boolean };
type RosterPage = Page<RosterEntry> & { counts: Record<"all" | MemberStatus, number> };
type CheckoutResponse = {
  payment: DuesPayment;
  payment_reference: string;
  checkout_url: string | null;
  access_code: string | null;
};
type Filter = "all" | MemberStatus;

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "pos", label: "POS" },
  { value: "manual", label: "Other" },
];
const STATUS_LABEL: Record<MemberStatus, string> = { paid: "Paid", pending: "Pending", unpaid: "Not paid" };

function naira(value: number) {
  return `NGN ${Math.round(value).toLocaleString("en-NG")}`;
}

function titleCase(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export default function DuesClient({
  workspace,
  initialCycles,
  initialSummary,
  initialPayments,
  payouts,
}: {
  workspace: Workspace;
  initialCycles: DuesCycle[];
  initialSummary: DuesSummary;
  initialPayments: Page<DuesPayment>;
  payouts: PayoutStatus;
}) {
  const [cycles, setCycles] = useState(initialCycles);
  const [summary, setSummary] = useState(initialSummary);
  const [ledger, setLedger] = useState(initialPayments);
  const [roster, setRoster] = useState<RosterPage | null>(null);
  const [rosterLoading, setRosterLoading] = useState(false);
  const rosterRequest = useRef(0);
  const [selectedCycleId, setSelectedCycleId] = useState<number | null>(initialCycles[0]?.id ?? null);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [recordingFor, setRecordingFor] = useState<number | null>(null);
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const [checkout, setCheckout] = useState<CheckoutResponse | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [deadline, setDeadline] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const collectRef = useRef<HTMLElement | null>(null);

  const selectedCycle = cycles.find((cycle) => cycle.id === selectedCycleId) || null;
  const memberCount = summary.member_count;
  const counts = roster?.counts ?? { all: 0, paid: 0, pending: 0, unpaid: 0 };
  const ledgerPage = Math.floor(ledger.offset / LEDGER_PAGE_SIZE) + 1;
  const ledgerPages = Math.max(1, Math.ceil(ledger.total / LEDGER_PAGE_SIZE));

  function cycleStats(cycle: DuesCycle) {
    const row = summary.cycles.find((item) => item.cycle_id === cycle.id);
    return {
      paidMembers: row?.paid_members ?? 0,
      collected: row?.collected ?? 0,
      expected: row?.expected ?? cycle.amount * memberCount,
    };
  }

  // The roster for the selected cycle: status filter and search run on the server, unpaid first.
  const loadRoster = useCallback(
    async (offset: number) => {
      if (!selectedCycleId) return;
      const request = ++rosterRequest.current;
      setRosterLoading(true);
      try {
        const page = Math.floor(offset / PAGE_SIZE) + 1;
        const result = await apiGet<RosterPage>(
          `/workspaces/${workspace.id}/dues-cycles/${selectedCycleId}/roster?${pageQuery(page, {
            status: filter === "all" ? undefined : filter,
            q: search.trim(),
          })}`,
        );
        if (request !== rosterRequest.current) return; // a newer search replaced this one
        setRoster((current) => (offset === 0 || !current ? result : { ...result, items: [...current.items, ...result.items] }));
      } catch (err) {
        if (request === rosterRequest.current) setError(err instanceof Error ? err.message : "Unable to load members.");
      } finally {
        if (request === rosterRequest.current) setRosterLoading(false);
      }
    },
    [workspace.id, selectedCycleId, filter, search],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => loadRoster(0), search ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [loadRoster, search]);

  async function loadLedger(page: number) {
    setLedger(await apiGet<Page<DuesPayment>>(`/workspaces/${workspace.id}/dues-payments?${pageQuery(page, {}, LEDGER_PAGE_SIZE)}`));
  }

  /** After a payment changes, re-read the totals, the roster and the ledger page in view. */
  async function refreshAll() {
    const [nextSummary] = await Promise.all([
      apiGet<DuesSummary>(`/workspaces/${workspace.id}/dues-cycles/summary`),
      loadRoster(0),
      loadLedger(ledgerPage),
    ]);
    setSummary(nextSummary);
  }

  function openCollect(cycleId: number) {
    setSelectedCycleId(cycleId);
    setRecordingFor(null);
    setCheckout(null);
    setFilter("all");
    window.setTimeout(() => collectRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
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

  function createCycle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    run(async () => {
      const cycle = await apiPost<DuesCycle, { name: string; amount: number; deadline?: string }>(`/workspaces/${workspace.id}/dues-cycles`, {
        name: name.trim(),
        amount: Number(amount),
        deadline: deadline || undefined,
      });
      setCycles((current) => [cycle, ...current]);
      setSummary((current) => ({
        ...current,
        cycles: [{ cycle_id: cycle.id, paid_members: 0, pending_members: 0, collected: 0, expected: cycle.amount * current.member_count }, ...current.cycles],
      }));
      setModalOpen(false);
      setName("");
      setAmount("");
      setDeadline("");
      openCollect(cycle.id);
      setNotice(`"${cycle.name}" created. Mark members as paid as their dues come in.`);
    });
  }

  function recordPayment(event: FormEvent<HTMLFormElement>, member: RosterEntry) {
    event.preventDefault();
    if (!selectedCycle) return;
    run(async () => {
      await apiPost<DuesPayment, { member_id: number; method: string; gateway_ref?: string; mark_paid: boolean }>(
        `/workspaces/${workspace.id}/dues-cycles/${selectedCycle.id}/payments/manual`,
        { member_id: member.member_id, method, gateway_ref: reference.trim() || undefined, mark_paid: true },
      );
      await refreshAll();
      setRecordingFor(null);
      setReference("");
      setNotice(`${member.full_name} marked as paid for ${selectedCycle.name}.`);
    });
  }

  function copyPayLink(cycle: DuesCycle) {
    run(async () => {
      const url = `${appOrigin()}${duesPayPath(workspace.slug, cycle.id)}`;
      try {
        await navigator.clipboard.writeText(url);
        setNotice("Payment page link copied. Share it in your group chat so members can pay.");
      } catch {
        setNotice(`Copy this link and share it: ${url}`);
      }
    });
  }

  function confirmPayment(paymentId: number) {
    run(async () => {
      await apiPost<DuesPayment, Record<string, never>>(`/workspaces/${workspace.id}/dues-payments/${paymentId}/confirm`, {});
      await refreshAll();
      setNotice("Payment confirmed.");
    });
  }

  function createPaymentLink(member: RosterEntry) {
    if (!selectedCycle) return;
    run(async () => {
      const response = await apiPost<CheckoutResponse, { member_id: number }>(
        `/workspaces/${workspace.id}/dues-cycles/${selectedCycle.id}/payments/checkout`,
        { member_id: member.member_id },
      );
      setCheckout(response);
      await refreshAll();
    });
  }

  return (
    <section className="page-stack dues-page">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Dues</p>
          <h1>Dues collection</h1>
          <p>Create a dues cycle, then track who has paid and record payments as they come in.</p>
        </div>
        <button type="button" className="btn-primary" onClick={() => setModalOpen(true)}>
          <span className="material-symbols-outlined" aria-hidden="true">
            add
          </span>
          New cycle
        </button>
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
          <small>Cycles</small>
          <strong>{cycles.length}</strong>
          <p>Dues cycles</p>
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
          <h2>No dues cycle yet</h2>
          <p>Create a cycle (for example &quot;2026 Session Dues, NGN 3,500&quot;) to start tracking who has paid.</p>
          <button type="button" className="btn-primary" onClick={() => setModalOpen(true)}>
            Create cycle
          </button>
        </article>
      ) : (
        <section className="dues-cycles">
          {cycles.map((cycle) => {
            const stats = cycleStats(cycle);
            const pct = memberCount ? Math.round((stats.paidMembers / memberCount) * 100) : 0;
            return (
              <article key={cycle.id} className={`dues-cycle-card ${selectedCycleId === cycle.id ? "active" : ""}`}>
                <div className="dues-cycle-top">
                  <div>
                    <h2>{cycle.name}</h2>
                    <p>
                      {naira(cycle.amount)} per member{cycle.deadline ? ` · due ${cycle.deadline}` : ""}
                    </p>
                  </div>
                  <button type="button" className={selectedCycleId === cycle.id ? "btn-primary" : "btn-secondary"} onClick={() => openCollect(cycle.id)}>
                    {selectedCycleId === cycle.id ? "Collecting" : "Collect"}
                  </button>
                </div>
                <div className="budget-progress">
                  <span style={{ width: `${pct}%` }} />
                </div>
                <div className="dues-cycle-stats">
                  <span>
                    <strong>{stats.paidMembers}</strong> of {memberCount} members paid
                  </span>
                  <span>
                    {naira(stats.collected)} of {naira(stats.expected)}
                  </span>
                </div>
              </article>
            );
          })}
        </section>
      )}

      {selectedCycle ? (
        <article className="panel-card dues-collect" ref={collectRef}>
          <div className="card-head">
            <div>
              <p className="eyebrow">Collect</p>
              <h2>{selectedCycle.name}</h2>
            </div>
            <input type="search" className="dues-search" placeholder="Search name or email" value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Search members" />
          </div>

          {payouts.ready ? (
            <div className="dues-share">
              <div>
                <strong>Let members pay online</strong>
                <p>Share one link with everyone. Each member enters their email, pays, and is marked as paid here.</p>
              </div>
              <div className="dues-share-actions">
                <button type="button" className="btn-secondary" onClick={() => copyPayLink(selectedCycle)} disabled={loading}>
                  Copy link
                </button>
                <SharePayPage path={duesPayPath(workspace.slug, selectedCycle.id)} filename={`${workspace.slug}-dues`} />
              </div>
            </div>
          ) : payouts.open ? (
            <div className="dues-share">
              <div>
                <strong>Let members pay online</strong>
                <p>
                  {payouts.can_manage
                    ? "Add your association's bank account first. Dues paid online go straight to it."
                    : "Ask your workspace owner to add your association's bank account."}
                </p>
              </div>
              {payouts.can_manage ? (
                <Link className="btn-secondary" href={`/${workspace.slug}/settings/payouts`}>
                  Add bank account
                </Link>
              ) : null}
            </div>
          ) : null}

          <div className="dues-filters" role="tablist" aria-label="Filter members">
            {(["all", "unpaid", "pending", "paid"] as Filter[]).map((key) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={filter === key}
                className={`dues-filter ${filter === key ? "active" : ""}`}
                onClick={() => setFilter(key)}
              >
                {key === "all" ? "All" : STATUS_LABEL[key]} <span>{counts[key]}</span>
              </button>
            ))}
          </div>

          {memberCount === 0 ? (
            <p className="muted-copy">No members yet. Invite members first, then track their dues here.</p>
          ) : !roster ? (
            <SkeletonLines lines={5} label="Loading members" />
          ) : roster.items.length === 0 ? (
            <p className="muted-copy">{rosterLoading ? "Searching…" : "No members match this filter."}</p>
          ) : (
            <>
            <ul className="dues-roster" aria-busy={rosterLoading}>
              {roster.items.map((member) => {
                const status = member.status;
                return (
                <li key={member.member_id}>
                  <div className="dues-roster-row">
                    <span className="dues-member">
                      <strong>{member.full_name}</strong>
                      {member.is_former ? <small>No longer a member</small> : member.email ? <small>{member.email}</small> : null}
                    </span>
                    <span className={`status-pill ${status === "paid" ? "ok" : status === "pending" ? "pending" : ""}`}>{STATUS_LABEL[status]}</span>
                    <span className="dues-roster-action">
                      {status === "unpaid" ? (
                        <>
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => {
                              setRecordingFor(recordingFor === member.member_id ? null : member.member_id);
                              setMethod("cash");
                              setReference("");
                            }}
                          >
                            Mark paid
                          </button>
                          {payouts.ready ? (
                            <button type="button" className="btn-ghost" onClick={() => createPaymentLink(member)} disabled={loading}>
                              Payment link
                            </button>
                          ) : null}
                        </>
                      ) : status === "pending" && member.pending_payment_id ? (
                        <button type="button" className="btn-secondary" onClick={() => confirmPayment(member.pending_payment_id!)} disabled={loading}>
                          Confirm
                        </button>
                      ) : (
                        <span className="material-symbols-outlined dues-done" aria-label="Paid">
                          check_circle
                        </span>
                      )}
                    </span>
                  </div>
                  {recordingFor === member.member_id ? (
                    <form className="dues-record-form" onSubmit={(event) => recordPayment(event, member)}>
                      <span>
                        Record {naira(selectedCycle.amount)} received from {member.full_name}
                      </span>
                      <select value={method} onChange={(event) => setMethod(event.target.value)} aria-label="Payment method">
                        {METHODS.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                      <input placeholder="Reference (optional)" value={reference} onChange={(event) => setReference(event.target.value)} aria-label="Reference" />
                      <button type="button" className="btn-ghost" onClick={() => setRecordingFor(null)}>
                        Cancel
                      </button>
                      <button type="submit" className="btn-primary" disabled={loading}>
                        Save as paid
                      </button>
                    </form>
                  ) : null}
                </li>
                );
              })}
            </ul>
            {roster.items.length < roster.total ? (
              <div className="event-guest-more">
                <span className="muted-copy">
                  Showing {roster.items.length} of {roster.total}
                </span>
                <button type="button" className="btn-secondary" onClick={() => loadRoster(roster.items.length)} disabled={rosterLoading}>
                  {rosterLoading ? "Loading…" : "Load more"}
                </button>
              </div>
            ) : null}
            </>
          )}

          {checkout ? (
            checkout.checkout_url ? (
              <p className="status-note">
                Payment link ready:{" "}
                <a href={checkout.checkout_url} target="_blank" rel="noreferrer">
                  open checkout
                </a>{" "}
                (reference {checkout.payment_reference}).
              </p>
            ) : (
              <p className="status-note">
                Online payments aren&apos;t set up yet, so this was recorded as a pending payment you can confirm once the money arrives.
              </p>
            )
          ) : null}
        </article>
      ) : null}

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
                  <th>Cycle</th>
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
                      {payment.status === "paid" ? (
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

      {modalOpen ? (
        <div className="modal-backdrop" role="presentation" onClick={() => setModalOpen(false)}>
          <section className="modal-card" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
            <div className="card-head compact">
              <div>
                <p className="eyebrow">Dues</p>
                <h2>New dues cycle</h2>
              </div>
              <button type="button" className="icon-button" aria-label="Close dues modal" onClick={() => setModalOpen(false)}>
                <span className="material-symbols-outlined" aria-hidden="true">
                  close
                </span>
              </button>
            </div>
            <form className="form-stack" onSubmit={createCycle}>
              <label>
                Cycle name
                <input placeholder="2026 Session dues" value={name} onChange={(event) => setName(event.target.value)} required minLength={2} />
              </label>
              <label>
                Amount per member (NGN)
                <input min="1" type="number" value={amount} onChange={(event) => setAmount(event.target.value)} required />
              </label>
              <label>
                Deadline
                <input type="date" value={deadline} onChange={(event) => setDeadline(event.target.value)} />
              </label>
              <div className="form-actions">
                <button type="button" className="btn-ghost" onClick={() => setModalOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn-primary" disabled={loading}>
                  {loading ? "Creating..." : "Create cycle"}
                </button>
              </div>
            </form>
          </section>
        </div>
      ) : null}
    </section>
  );
}

/** Preview and QR code. The address comes from the browser, so it is filled in after the page loads. */
function SharePayPage({ path, filename }: { path: string; filename: string }) {
  const [origin, setOrigin] = useState("");
  useEffect(() => setOrigin(appOrigin()), []);
  return (
    <>
      <a className="btn-ghost" href={path} target="_blank" rel="noreferrer">
        Open page
      </a>
      {origin ? <QRCodeDownload url={`${origin}${path}`} filename={filename} label="QR code" /> : null}
    </>
  );
}
