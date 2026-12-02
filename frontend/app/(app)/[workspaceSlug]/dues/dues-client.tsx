"use client";

import { FormEvent, useMemo, useRef, useState } from "react";

import { apiPost } from "@/lib/api";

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
type CheckoutResponse = {
  payment: DuesPayment;
  payment_reference: string;
  checkout_url: string | null;
  access_code: string | null;
};
type MemberStatus = "paid" | "pending" | "unpaid";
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
  initialPayments,
  members,
}: {
  workspace: Workspace;
  initialCycles: DuesCycle[];
  initialPayments: DuesPayment[];
  members: Member[];
}) {
  const [cycles, setCycles] = useState(initialCycles);
  const [payments, setPayments] = useState(initialPayments);
  const [selectedCycleId, setSelectedCycleId] = useState<number | null>(initialCycles[0]?.id ?? null);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [recordingFor, setRecordingFor] = useState<number | null>(null);
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const [linkMemberId, setLinkMemberId] = useState("");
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
  const membersById = useMemo(() => new Map(members.map((member) => [member.id, member])), [members]);

  const totalPaid = useMemo(
    () => payments.filter((payment) => payment.status === "paid").reduce((sum, payment) => sum + payment.amount, 0),
    [payments],
  );

  function statusFor(cycleId: number, memberId: number): MemberStatus {
    const own = payments.filter((payment) => payment.cycle_id === cycleId && payment.member_id === memberId);
    if (own.some((payment) => payment.status === "paid")) return "paid";
    if (own.some((payment) => payment.status === "pending" || payment.status === "initiated")) return "pending";
    return "unpaid";
  }

  function cycleStats(cycle: DuesCycle) {
    const paidMembers = members.filter((member) => statusFor(cycle.id, member.id) === "paid").length;
    const collected = payments
      .filter((payment) => payment.cycle_id === cycle.id && payment.status === "paid")
      .reduce((sum, payment) => sum + payment.amount, 0);
    return { paidMembers, collected, expected: cycle.amount * members.length };
  }

  const roster = useMemo(() => {
    if (!selectedCycle) return [];
    const query = search.trim().toLowerCase();
    return members
      .map((member) => ({ member, status: statusFor(selectedCycle.id, member.id) }))
      .filter(({ member, status }) => (filter === "all" || status === filter) && (!query || member.full_name.toLowerCase().includes(query)))
      .sort((a, b) => ["unpaid", "pending", "paid"].indexOf(a.status) - ["unpaid", "pending", "paid"].indexOf(b.status));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCycle, members, payments, filter, search]);

  const counts = useMemo(() => {
    const result = { all: members.length, paid: 0, pending: 0, unpaid: 0 };
    if (!selectedCycle) return result;
    members.forEach((member) => {
      result[statusFor(selectedCycle.id, member.id)] += 1;
    });
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCycle, members, payments]);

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
      setModalOpen(false);
      setName("");
      setAmount("");
      setDeadline("");
      openCollect(cycle.id);
      setNotice(`"${cycle.name}" created. Mark members as paid as their dues come in.`);
    });
  }

  function recordPayment(event: FormEvent<HTMLFormElement>, member: Member) {
    event.preventDefault();
    if (!selectedCycle) return;
    run(async () => {
      const payment = await apiPost<DuesPayment, { member_id: number; method: string; gateway_ref?: string; mark_paid: boolean }>(
        `/workspaces/${workspace.id}/dues-cycles/${selectedCycle.id}/payments/manual`,
        { member_id: member.id, method, gateway_ref: reference.trim() || undefined, mark_paid: true },
      );
      setPayments((current) => [payment, ...current]);
      setRecordingFor(null);
      setReference("");
      setNotice(`${member.full_name} marked as paid for ${selectedCycle.name}.`);
    });
  }

  function confirmPayment(paymentId: number) {
    run(async () => {
      const payment = await apiPost<DuesPayment, Record<string, never>>(`/workspaces/${workspace.id}/dues-payments/${paymentId}/confirm`, {});
      setPayments((current) => current.map((item) => (item.id === payment.id ? payment : item)));
      setNotice("Payment confirmed.");
    });
  }

  function confirmPendingFor(memberId: number) {
    if (!selectedCycle) return;
    const pending = payments.find(
      (payment) => payment.cycle_id === selectedCycle.id && payment.member_id === memberId && payment.status !== "paid",
    );
    if (pending) confirmPayment(pending.id);
  }

  function createPaymentLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedCycle || !linkMemberId) return;
    run(async () => {
      const response = await apiPost<CheckoutResponse, { member_id: number }>(
        `/workspaces/${workspace.id}/dues-cycles/${selectedCycle.id}/payments/checkout`,
        { member_id: Number(linkMemberId) },
      );
      setCheckout(response);
      setPayments((current) => [response.payment, ...current]);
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
          <strong>{naira(totalPaid)}</strong>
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
          <strong>{payments.filter((payment) => payment.status === "pending" || payment.status === "initiated").length}</strong>
          <p>Waiting for confirmation</p>
        </article>
        <article className="metric-card">
          <span className="material-symbols-outlined" aria-hidden="true">
            check_circle
          </span>
          <small>Confirmed</small>
          <strong>{payments.filter((payment) => payment.status === "paid").length}</strong>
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
            const pct = members.length ? Math.round((stats.paidMembers / members.length) * 100) : 0;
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
                    <strong>{stats.paidMembers}</strong> of {members.length} members paid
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
            <input className="dues-search" placeholder="Search members" value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Search members" />
          </div>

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

          {members.length === 0 ? (
            <p className="muted-copy">No members yet. Invite members first, then track their dues here.</p>
          ) : roster.length === 0 ? (
            <p className="muted-copy">No members match this filter.</p>
          ) : (
            <ul className="dues-roster">
              {roster.map(({ member, status }) => (
                <li key={member.id}>
                  <div className="dues-roster-row">
                    <span className="dues-member">
                      <strong>{member.full_name}</strong>
                      {member.email ? <small>{member.email}</small> : null}
                    </span>
                    <span className={`status-pill ${status === "paid" ? "ok" : status === "pending" ? "pending" : ""}`}>{STATUS_LABEL[status]}</span>
                    <span className="dues-roster-action">
                      {status === "unpaid" ? (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => {
                            setRecordingFor(recordingFor === member.id ? null : member.id);
                            setMethod("cash");
                            setReference("");
                          }}
                        >
                          Mark paid
                        </button>
                      ) : status === "pending" ? (
                        <button type="button" className="btn-secondary" onClick={() => confirmPendingFor(member.id)} disabled={loading}>
                          Confirm
                        </button>
                      ) : (
                        <span className="material-symbols-outlined dues-done" aria-label="Paid">
                          check_circle
                        </span>
                      )}
                    </span>
                  </div>
                  {recordingFor === member.id ? (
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
              ))}
            </ul>
          )}

          <details className="dues-link-panel">
            <summary>Send an online payment link instead</summary>
            <form className="dues-link-form" onSubmit={createPaymentLink}>
              <select value={linkMemberId} onChange={(event) => setLinkMemberId(event.target.value)} aria-label="Member to send a link to" required>
                <option value="">Choose a member</option>
                {members.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.full_name}
                  </option>
                ))}
              </select>
              <button type="submit" className="btn-secondary" disabled={loading || !linkMemberId}>
                Create payment link
              </button>
            </form>
            {checkout ? (
              checkout.checkout_url ? (
                <p className="muted-copy">
                  Link ready:{" "}
                  <a href={checkout.checkout_url} target="_blank" rel="noreferrer">
                    open checkout
                  </a>{" "}
                  (reference {checkout.payment_reference}).
                </p>
              ) : (
                <p className="muted-copy">
                  Online payments aren&apos;t set up yet, so this was recorded as a pending payment you can confirm once the money arrives.
                </p>
              )
            ) : null}
          </details>
        </article>
      ) : null}

      <article className="panel-card">
        <div className="card-head">
          <h2>Payment ledger</h2>
          <span className="status-pill">{payments.length} records</span>
        </div>
        {payments.length === 0 ? (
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
                {payments.map((payment) => (
                  <tr key={payment.id}>
                    <td>{payment.member_name || (payment.member_id ? membersById.get(payment.member_id)?.full_name : null) || "No member linked"}</td>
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
