import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import BrandWordmark from "@/components/brand-wordmark";
import { DuesPayForm } from "@/components/public/dues-pay-form";
import { DuesReceipt } from "@/components/public/dues-receipt";
import VerifiedBadge from "@/components/verified-badge";
import { forwardIfMoved } from "@/lib/moved-address";
import { duesPayPath } from "@/lib/app-url";
import { formatDeadline, formatNaira, getPublicDues } from "@/lib/api/public-dues";

type Props = {
  params: Promise<{ workspaceSlug: string; cycleId: string }>;
  searchParams: Promise<{ reference?: string | string[] }>;
};

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { workspaceSlug, cycleId } = await props.params;
  const result = await getPublicDues(workspaceSlug, cycleId);
  if (!result.dues) return { title: "Pay dues | Quorum", robots: { index: false } };
  const { dues } = result;
  const title = `Pay ${dues.cycle_name} | ${dues.workspace_name}`;
  const description = `Pay your ${dues.workspace_name} dues of ${formatNaira(dues.amount)} online.`;
  return { title, description, robots: { index: false }, openGraph: { title, description, type: "website" } };
}

export default async function PayDuesPage(props: Props) {
  const { workspaceSlug, cycleId } = await props.params;
  const { reference: rawReference } = await props.searchParams;
  const reference = Array.isArray(rawReference) ? rawReference[0] : rawReference;

  // Back from checkout: the receipt loads (and retries) by itself.
  if (reference) {
    return (
      <PayShell>
        <DuesReceipt workspaceSlug={workspaceSlug} cycleId={cycleId} reference={reference} />
      </PayShell>
    );
  }

  const result = await getPublicDues(workspaceSlug, cycleId);
  if (result.missing) notFound();
  if (!result.dues) {
    return (
      <PayShell>
        <section className="donation-card">
          <h1>This page didn&apos;t load</h1>
          <p>We couldn&apos;t reach Quorum just now. Nothing has been charged.</p>
          <a className="btn-primary wide pay-again" href={duesPayPath(workspaceSlug, Number(cycleId))}>
            Try again
          </a>
        </section>
      </PayShell>
    );
  }

  const { dues } = result;
  await forwardIfMoved(workspaceSlug, dues.workspace_slug, (address) => duesPayPath(address, dues.cycle_id));
  return (
    <PayShell>
      <section className="donation-card">
        <p className="eyebrow">
          {dues.workspace_name} <VerifiedBadge verified={dues.verified} address={dues.workspace_slug} />
        </p>
        <h1>{dues.cycle_name}</h1>
        <p className="pay-amount">{formatNaira(dues.amount)}</p>
        {dues.deadline ? <p>Due {formatDeadline(dues.deadline)}</p> : null}
        {dues.paid_to ? <p>Paid to {dues.paid_to}</p> : null}
        {dues.online_payments ? (
          <DuesPayForm workspaceSlug={dues.workspace_slug} cycleId={dues.cycle_id} amount={dues.amount} />
        ) : dues.closed ? (
          <p className="status-note">These dues are closed. If you still need to pay, ask an officer of {dues.workspace_name}.</p>
        ) : (
          <p className="status-note">Online payment isn&apos;t open yet. Ask an officer of {dues.workspace_name} how to pay.</p>
        )}
      </section>
    </PayShell>
  );
}

function PayShell({ children }: { children: React.ReactNode }) {
  return (
    <main className="donation-page pay-page">
      <nav className="donation-nav">
        <BrandWordmark />
        <span>Dues payment</span>
      </nav>
      {children}
      <p className="pay-foot">
        <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link>
      </p>
    </main>
  );
}
