"use client";

import Link from "next/link";
import { FormEvent, use, useEffect, useState } from "react";

import CodeField from "@/components/code-field";
import { SkeletonLines } from "@/components/skeleton";
import { apiDelete, apiGet, apiPost, apiPut } from "@/lib/api";
import { useTwoStep } from "@/lib/two-step";
import { usePageFailure } from "@/lib/use-page-failure";

type Workspace = { id: number; name: string; slug: string };
type Bank = { id: number; name: string };
type PayoutAccount = {
  open: boolean;
  ready: boolean;
  can_manage: boolean;
  bank_name: string | null;
  account_name: string | null;
  account_last4: string | null;
  updated_by: string | null;
  updated_at: string | null;
  platform_fee_percent: number;
};

function message(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback;
}

function changedOn(value: string) {
  const date = new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}

export default function PayoutsPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const { workspaceSlug } = use(props.params);
  const failPage = usePageFailure();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [account, setAccount] = useState<PayoutAccount | null>(null);
  const [banks, setBanks] = useState<Bank[]>([]);
  const [editing, setEditing] = useState(false);
  const [bankId, setBankId] = useState("");
  const [number, setNumber] = useState("");
  const [holder, setHolder] = useState<string | null>(null); // the name to confirm, once checked
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const { status: twoStep } = useTwoStep();
  const [stopping, setStopping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const found = await apiGet<Workspace>(`/workspaces/slug/${workspaceSlug}`);
        const status = await apiGet<PayoutAccount>(`/workspaces/${found.id}/payout-account`);
        setWorkspace(found);
        setAccount(status);
        if (status.open && status.can_manage) {
          setBanks(await apiGet<Bank[]>(`/workspaces/${found.id}/payout-account/banks`));
        }
      } catch (err) {
        failPage(err);
      }
    }
    load();
  }, [workspaceSlug, failPage]);

  async function run(action: (base: string) => Promise<void>) {
    if (!workspace) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action(`/workspaces/${workspace.id}/payout-account`);
    } catch (err) {
      setError(message(err, "Something went wrong. Try again."));
    } finally {
      setBusy(false);
    }
  }

  function closeForm() {
    setEditing(false);
    setBankId("");
    setNumber("");
    setHolder(null);
    setPassword("");
    setCode("");
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const details = { bank_id: Number(bankId), account_number: number };
    run(async (base) => {
      if (!holder) {
        const result = await apiPost<{ account_name: string }, typeof details>(`${base}/check`, details);
        setHolder(result.account_name);
        return;
      }
      setAccount(await apiPut<PayoutAccount, typeof details & { password: string; code?: string }>(base, { ...details, password, code: code || undefined }));
      closeForm();
      setNotice("Saved. Members can now pay dues online.");
    });
  }

  function stop() {
    run(async (base) => {
      await apiDelete(base);
      setAccount(await apiGet<PayoutAccount>(base));
      setStopping(false);
      setNotice("Online payments are off. You can still record payments by hand.");
    });
  }

  const showForm = account?.open && account.can_manage && (editing || !account.ready);
  const turnOnFirst = twoStep?.available && !twoStep.on;

  return (
    <section className="page-stack payouts-page">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Settings</p>
          <h1>Online payments</h1>
          <p>Dues and donations paid online go straight to your association&apos;s bank account.</p>
        </div>
        <Link href={`/${workspaceSlug}/settings/workspace`} className="btn-ghost">
          Workspace settings
        </Link>
      </header>

      {notice ? (
        <p className="status-note" role="status">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {!account ? (
        error ? null : <article className="panel-card"><SkeletonLines lines={5} /></article>
      ) : (
        <article className="panel-card">
          {!account.open ? (
            <>
              <h2>Not open yet</h2>
              <p>
                Online payments aren&apos;t open on Quorum yet. You&apos;ll add your bank account here when they are. Until
                then, record dues by hand on the Dues page.
              </p>
            </>
          ) : account.ready && !editing ? (
            <>
              <div className="card-head">
                <h2>Bank account</h2>
                <span className="status-pill ok">On</span>
              </div>
              <dl className="payout-details">
                <div>
                  <dt>Account name</dt>
                  <dd>{account.account_name}</dd>
                </div>
                <div>
                  <dt>Bank</dt>
                  <dd>{account.bank_name}</dd>
                </div>
                <div>
                  <dt>Account number</dt>
                  <dd>Ends in {account.account_last4}</dd>
                </div>
                {account.updated_at ? (
                  <div>
                    <dt>Last changed</dt>
                    <dd>
                      {changedOn(account.updated_at)}
                      {account.updated_by ? ` by ${account.updated_by}` : ""}
                    </dd>
                  </div>
                ) : null}
              </dl>
              {account.can_manage ? (
                stopping ? (
                  <div className="payout-stop">
                    <p>Members won&apos;t be able to pay online until you add the account again. Turn it off?</p>
                    <div className="form-actions">
                      <button type="button" className="btn-ghost" onClick={() => setStopping(false)} disabled={busy}>
                        Keep it on
                      </button>
                      <button type="button" className="btn-secondary" onClick={stop} disabled={busy}>
                        {busy ? "Turning off…" : "Turn off"}
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="form-actions">
                    <button type="button" className="btn-ghost" onClick={() => setStopping(true)}>
                      Turn off online payments
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => {
                        setNotice(null);
                        setEditing(true);
                      }}
                    >
                      Change bank account
                    </button>
                  </div>
                )
              ) : null}
            </>
          ) : showForm && turnOnFirst ? (
            <>
              <h2>Protect your account first</h2>
              <p>
                Whoever can change this bank account controls your association&apos;s money. Turn on two-step sign-in, then come
                back here.
              </p>
              <div className="form-actions">
                <Link href={`/${workspaceSlug}/settings/two-step`} className="btn-primary">
                  Turn on two-step sign-in
                </Link>
              </div>
            </>
          ) : showForm ? (
            <>
              <h2>{account.ready ? "Change bank account" : "Add your bank account"}</h2>
              <p>
                Use your association&apos;s own account where you can. Students see the account name and bank before they pay.
              </p>
              <form className="form-stack" onSubmit={submit}>
                <label>
                  Bank
                  <span className="select-shell">
                    <select
                      value={bankId}
                      onChange={(event) => {
                        setBankId(event.target.value);
                        setHolder(null);
                      }}
                      required
                    >
                      <option value="">Choose a bank</option>
                      {banks.map((bank) => (
                        <option key={bank.id} value={bank.id}>
                          {bank.name}
                        </option>
                      ))}
                    </select>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      expand_more
                    </span>
                  </span>
                </label>
                <label>
                  Account number
                  <input
                    inputMode="numeric"
                    autoComplete="off"
                    placeholder="10 digits"
                    maxLength={14}
                    value={number}
                    onChange={(event) => {
                      setNumber(event.target.value);
                      setHolder(null);
                    }}
                    required
                  />
                </label>
                {holder ? (
                  <>
                    <div className="payout-holder" role="status">
                      <small>This account belongs to</small>
                      <strong>{holder}</strong>
                      <p>If that isn&apos;t right, change the bank or number above.</p>
                    </div>
                    <label>
                      Your Quorum password
                      <input
                        type="password"
                        autoComplete="current-password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        required
                      />
                    </label>
                    {twoStep?.on ? <CodeField value={code} onChange={setCode} /> : null}
                  </>
                ) : null}
                <div className="form-actions">
                  {account.ready || holder ? (
                    <button type="button" className="btn-ghost" onClick={closeForm} disabled={busy}>
                      Cancel
                    </button>
                  ) : null}
                  <button type="submit" className="btn-primary" disabled={busy}>
                    {holder ? (busy ? "Saving…" : "Use this account") : busy ? "Checking…" : "Check account"}
                  </button>
                </div>
              </form>
            </>
          ) : (
            <>
              <h2>Not set up</h2>
              <p>Ask your workspace owner to add your association&apos;s bank account.</p>
            </>
          )}
        </article>
      )}

      {account?.open ? (
        <p className="muted-copy">
          The payment provider&apos;s charge is taken from each payment before it reaches you.
          {account.platform_fee_percent > 0 ? ` Quorum also keeps ${account.platform_fee_percent}% of each payment.` : ""} Everyone
          who can change this account gets an email when it changes.
        </p>
      ) : null}
    </section>
  );
}
