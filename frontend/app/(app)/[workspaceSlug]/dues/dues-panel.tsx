"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import QRCodeDownload from "@/components/QRCodeDownload";
import { SkeletonLines } from "@/components/skeleton";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import { formatDeadline } from "@/lib/api/public-dues";
import { appOrigin, duesPayPath } from "@/lib/app-url";
import { PAGE_SIZE, pageQuery, type Page } from "@/lib/paging";

import DuesForm, { type DuesValues } from "./dues-form";
import { duesState, naira, type CycleSummary, type DuesCycle, type DuesPayment, type PayoutStatus } from "./dues-shared";

type Workspace = { id: number; slug: string; name: string };
type MemberStatus = "paid" | "pending" | "unpaid";
type Filter = "all" | MemberStatus;
type RosterEntry = { member_id: number; full_name: string; email?: string | null; status: MemberStatus; pending_payment_id?: number | null; is_former?: boolean };
type RosterPage = Page<RosterEntry> & { counts: Record<Filter, number> };
/** A list, with what was asked for, so one filter's members are never shown under another. */
type Loaded = RosterPage & { filter: Filter; q: string };
type CheckoutResponse = { payment: DuesPayment; payment_reference: string; checkout_url: string | null; access_code: string | null };

/** What the signed-in person's role lets them do here. The server checks again. */
export type DuesAbilities = { manage: boolean; confirm: boolean; record: boolean; announce: boolean };

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "pos", label: "POS" },
  { value: "manual", label: "Other" },
];
const STATUS_LABEL: Record<MemberStatus, string> = { paid: "Paid", pending: "Pending", unpaid: "Not paid" };

/** One set of dues, opened over the page: how members pay, who has paid, and editing or closing it. */
export default function DuesPanel({
  workspace,
  dues,
  stats,
  memberCount,
  payouts,
  allowed,
  isNewest,
  onChanged,
  onPaid,
  onClose,
}: {
  workspace: Workspace;
  dues: DuesCycle;
  stats: CycleSummary;
  memberCount: number;
  payouts: PayoutStatus;
  allowed: DuesAbilities;
  /** Announcements to people who owe go by the newest dues, so reminders are only offered there. */
  isNewest: boolean;
  onChanged: (dues: DuesCycle) => void;
  /** Payments changed, so the totals and the ledger behind this need reading again. */
  onPaid: () => Promise<void>;
  onClose: () => void;
}) {
  const [roster, setRoster] = useState<Loaded | null>(null);
  const [everyone, setEveryone] = useState<Loaded | null>(null); // the whole list, once we have it
  const [rosterLoading, setRosterLoading] = useState(false);
  const [rosterFailed, setRosterFailed] = useState(false);
  const rosterRequest = useRef(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [recordingFor, setRecordingFor] = useState<number | null>(null);
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const [checkout, setCheckout] = useState<CheckoutResponse | null>(null);
  const [editing, setEditing] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const panel = useRef<HTMLElement | null>(null);

  const closed = Boolean(dues.closed_at);
  const online = payouts.ready && !closed;
  const state = duesState(dues);

  // Answer a click at once: filter the members we already have while the server's list is on its way.
  const known = !search.trim() ? everyone : null;
  const matches = roster?.filter === filter;
  const shownItems = matches ? roster!.items : known ? known.items.filter((member) => filter === "all" || member.status === filter) : null;
  const shownTotal = matches ? roster!.total : (shownItems?.length ?? 0);
  const counts = roster?.counts ?? known?.counts;

  // The filter and search run on the server, so they cover everyone, not just the first page. Unpaid first.
  const loadRoster = useCallback(
    async (offset: number) => {
      const request = ++rosterRequest.current;
      setRosterLoading(true);
      setRosterFailed(false);
      const q = search.trim();
      try {
        const page = Math.floor(offset / PAGE_SIZE) + 1;
        const result = await apiGet<RosterPage>(
          `/workspaces/${workspace.id}/dues-cycles/${dues.id}/roster?${pageQuery(page, { status: filter === "all" ? undefined : filter, q })}`,
        );
        if (request !== rosterRequest.current) return; // a newer search replaced this one
        const loaded = { ...result, filter, q };
        setRoster((current) => (offset === 0 || !current ? loaded : { ...loaded, items: [...current.items, ...result.items] }));
        if (offset === 0 && filter === "all" && !q && result.items.length === result.total) setEveryone(loaded);
      } catch (err) {
        if (request !== rosterRequest.current) return;
        setRosterFailed(true);
        setError(err instanceof Error ? err.message : "Unable to load members.");
      } finally {
        if (request === rosterRequest.current) setRosterLoading(false);
      }
    },
    [workspace.id, dues.id, filter, search],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => loadRoster(0), search ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [loadRoster, search]);

  // Behave like a window: focus moves in, the page behind stays still, and focus goes back on closing.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    panel.current?.focus();
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      before?.focus?.();
    };
  }, []);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        if (!loading) onClose();
      } else if (event.key === "Tab" && panel.current) {
        const stops = [...panel.current.querySelectorAll<HTMLElement>("a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled)")];
        const edge = event.shiftKey ? stops[0] : stops[stops.length - 1];
        if (document.activeElement === edge || (event.shiftKey && document.activeElement === panel.current)) {
          event.preventDefault();
          (event.shiftKey ? stops[stops.length - 1] : stops[0])?.focus();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [loading, onClose]);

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

  async function refresh() {
    setEveryone(null); // out of date now
    await Promise.all([loadRoster(0), onPaid()]);
  }

  function save(values: DuesValues) {
    run(async () => {
      const updated = await apiPatch<DuesCycle, Partial<DuesValues>>(`/workspaces/${workspace.id}/dues-cycles/${dues.id}`, values);
      onChanged(updated);
      setEditing(false);
      setNotice("Changes saved.");
      if (updated.amount !== dues.amount) await onPaid();
    });
  }

  function setClosed(close: boolean) {
    if (close && !window.confirm(`Close ${dues.name}? Members won't be able to pay it online. Your records stay, and you can reopen it any time.`)) return;
    run(async () => {
      onChanged(await apiPatch<DuesCycle, { closed: boolean }>(`/workspaces/${workspace.id}/dues-cycles/${dues.id}`, { closed: close }));
      setCheckout(null);
      setNotice(close ? "Closed. Members can't pay this online any more." : "Open again.");
    });
  }

  function recordPayment(event: FormEvent<HTMLFormElement>, member: RosterEntry) {
    event.preventDefault();
    run(async () => {
      await apiPost<DuesPayment, { member_id: number; method: string; gateway_ref?: string; mark_paid: boolean }>(
        `/workspaces/${workspace.id}/dues-cycles/${dues.id}/payments/manual`,
        { member_id: member.member_id, method, gateway_ref: reference.trim() || undefined, mark_paid: true },
      );
      await refresh();
      setRecordingFor(null);
      setReference("");
      setNotice(`${member.full_name} is marked as paid.`);
    });
  }

  function confirmPayment(paymentId: number) {
    run(async () => {
      await apiPost<DuesPayment, Record<string, never>>(`/workspaces/${workspace.id}/dues-payments/${paymentId}/confirm`, {});
      await refresh();
      setNotice("Payment confirmed.");
    });
  }

  function createPaymentLink(member: RosterEntry) {
    run(async () => {
      setCheckout(
        await apiPost<CheckoutResponse, { member_id: number }>(`/workspaces/${workspace.id}/dues-cycles/${dues.id}/payments/checkout`, {
          member_id: member.member_id,
        }),
      );
      await refresh();
    });
  }

  function copyPayLink() {
    run(async () => {
      const url = `${appOrigin()}${duesPayPath(workspace.slug, dues.id)}`;
      try {
        await navigator.clipboard.writeText(url);
        setNotice("Link copied. Share it in your group chat so members can pay.");
      } catch {
        setNotice(`Copy this link and share it: ${url}`);
      }
    });
  }

  function reminder() {
    const lines = [`${dues.name} is ${naira(dues.amount)}${dues.deadline ? `, due ${formatDeadline(dues.deadline)}` : ""}.`];
    if (online) lines.push(`Pay here: ${appOrigin()}${duesPayPath(workspace.slug, dues.id)}`);
    lines.push("If you've already paid, please tell an officer so we can mark it.");
    const query = new URLSearchParams({ audience: "dues_defaulters", title: `Please pay ${dues.name}`, body: lines.join("\n\n") });
    return `/${workspace.slug}/announcements?${query}`;
  }

  return (
    <div className="modal-backdrop" role="presentation" onClick={() => !loading && onClose()}>
      <section ref={panel} tabIndex={-1} className="modal-card dues-panel" role="dialog" aria-modal="true" aria-labelledby="dues-panel-title" onClick={(event) => event.stopPropagation()}>
        <header className="dues-panel-head">
          <div>
            <span className={`status-pill plain ${state.tone}`}>{state.label}</span>
            <h2 id="dues-panel-title">{dues.name}</h2>
            <p>
              {naira(dues.amount)} per member{dues.deadline ? ` · due ${formatDeadline(dues.deadline)}` : ""}
            </p>
          </div>
          <div className="dues-panel-actions">
            {allowed.manage && !editing ? (
              <>
                <button type="button" className="btn-secondary" onClick={() => setEditing(true)} disabled={loading}>
                  Edit
                </button>
                <button type="button" className="btn-secondary" onClick={() => setClosed(!closed)} disabled={loading}>
                  {closed ? "Reopen" : "Close dues"}
                </button>
              </>
            ) : null}
            <button type="button" className="icon-button" aria-label="Close window" onClick={onClose} disabled={loading}>
              <span className="material-symbols-outlined" aria-hidden="true">
                close
              </span>
            </button>
          </div>
        </header>

        {notice ? <p className="status-note" role="status">{notice}</p> : null}
        {error ? <p className="form-error" role="alert">{error}</p> : null}

        {editing ? (
          <div className="dues-panel-edit">
            <DuesForm
              dues={dues}
              memberCount={memberCount}
              amountFixed={stats.paid_members + stats.pending_members > 0}
              busy={loading}
              onSave={save}
              onCancel={() => setEditing(false)}
            />
          </div>
        ) : null}

        <div className="dues-cycle-stats">
          <span>
            <strong>{stats.paid_members}</strong> of {memberCount} members paid
          </span>
          <span>
            {naira(stats.collected)} of {naira(stats.expected)}
          </span>
        </div>

        <section className="dues-share">
          <div>
            <strong>How members pay</strong>
            {closed ? (
              <p>These dues are closed, so the payment page is off. You can still record money you&apos;ve received.</p>
            ) : payouts.ready ? (
              <p>Share the payment link. Each member enters their email, pays into your association&apos;s bank account, and is marked as paid here.</p>
            ) : payouts.open ? (
              <p>
                {payouts.can_manage
                  ? "Add your association's bank account and you'll get a payment link to share. Until then, collect cash or transfers yourself and mark each person as paid below."
                  : "Members pay an officer by cash or transfer, and an officer marks them as paid. To take payments online, your workspace owner has to add a bank account."}
              </p>
            ) : (
              <p>
                Online payment isn&apos;t switched on in Quorum yet. For now, tell members where to send the money.{" "}
                {allowed.record ? "When it arrives, mark each person as paid below." : "An officer marks each person as paid when it arrives."}
              </p>
            )}
          </div>
          <div className="dues-share-actions">
            {online ? (
              <>
                <button type="button" className="btn-secondary" onClick={copyPayLink} disabled={loading}>
                  Copy payment link
                </button>
                <SharePayPage path={duesPayPath(workspace.slug, dues.id)} filename={`${workspace.slug}-dues`} />
              </>
            ) : payouts.open && !payouts.ready && payouts.can_manage && !closed ? (
              <Link className="btn-secondary" href={`/${workspace.slug}/settings/payouts`}>
                Add bank account
              </Link>
            ) : null}
            {allowed.announce && isNewest && !closed && stats.paid_members < memberCount ? (
              <Link className="btn-ghost" href={reminder()}>
                Remind people who haven&apos;t paid
              </Link>
            ) : null}
          </div>
        </section>

        <div className="card-head">
          <h3>Members</h3>
          <input type="search" className="dues-search" placeholder="Search name or email" value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Search members" />
        </div>
        <div className="dues-filters" role="group" aria-label="Filter members">
          {(["all", "unpaid", "pending", "paid"] as Filter[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              className={`dues-filter ${filter === key ? "active" : ""}`}
              onClick={() => {
                setFilter(key);
                setRecordingFor(null);
              }}
            >
              {key === "all" ? "All" : STATUS_LABEL[key]} <span>{counts ? counts[key] : "…"}</span>
            </button>
          ))}
        </div>

        {!shownItems ? (
          rosterFailed ? (
            <button type="button" className="btn-secondary" onClick={() => loadRoster(0)}>
              Try again
            </button>
          ) : (
            <SkeletonLines lines={5} label="Loading members" />
          )
        ) : shownItems.length === 0 ? (
          <p className="muted-copy">
            {rosterLoading
              ? "Searching…"
              : search.trim()
                ? "Nobody matches that search."
                : filter === "all"
                  ? "No members yet. Add people on the Members page and they appear here."
                  : filter === "unpaid"
                    ? "Everyone has paid or is waiting to be confirmed."
                    : filter === "pending"
                      ? "Nothing is waiting to be confirmed."
                      : "Nobody has paid yet."}
          </p>
        ) : (
          <>
            <ul className="dues-roster" aria-busy={rosterLoading && matches && roster?.q !== search.trim()}>
              {shownItems.map((member) => {
                const status = member.status;
                return (
                <li key={member.member_id}>
                  <div className="dues-roster-row">
                    <span className="dues-member">
                      <strong>{member.full_name}</strong>
                      {member.is_former ? <small>No longer a member</small> : member.email ? <small>{member.email}</small> : null}
                    </span>
                    <span className={`status-pill plain ${status === "paid" ? "ok" : status === "pending" ? "pending" : ""}`}>{STATUS_LABEL[status]}</span>
                    <span className="dues-roster-action">
                      {status === "unpaid" ? (
                        <>
                          {allowed.record ? (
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
                          ) : null}
                          {online ? (
                            <button type="button" className="btn-ghost" onClick={() => createPaymentLink(member)} disabled={loading}>
                              Payment link
                            </button>
                          ) : null}
                        </>
                      ) : status === "pending" ? (allowed.confirm && member.pending_payment_id ? (
                        <button type="button" className="btn-secondary" onClick={() => confirmPayment(member.pending_payment_id!)} disabled={loading}>
                          Confirm
                        </button>
                      ) : null) : (
                        <span className="material-symbols-outlined dues-done" aria-label="Paid">
                          check_circle
                        </span>
                      )}
                    </span>
                  </div>
                  {recordingFor === member.member_id ? (
                    <form className="dues-record-form" onSubmit={(event) => recordPayment(event, member)}>
                      <span>
                        Record {naira(dues.amount)} received from {member.full_name}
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
            {shownItems.length < shownTotal ? (
              <div className="event-guest-more">
                <span className="muted-copy">
                  Showing {shownItems.length} of {shownTotal}
                </span>
                <button type="button" className="btn-secondary" onClick={() => loadRoster(shownItems.length)} disabled={rosterLoading}>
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
      </section>
    </div>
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
