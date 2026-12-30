import Link from "next/link";

import BrandWordmark from "@/components/brand-wordmark";
import ThemeToggle from "@/components/theme-toggle";
import { SUPPORT_EMAIL } from "@/lib/support";

export const metadata = {
  title: "Terms of Service | Quorum",
  description: "Terms of service for Quorum, the student body operating system.",
};

const termsSections = [
  {
    title: "Using Quorum",
    body: [
      "By creating an account or using a workspace, you agree to these terms. If you create a workspace for a student body, you confirm that you are allowed to act for it.",
      "Quorum is in early access. Features may change, and the service may sometimes be slow or unavailable.",
    ],
  },
  {
    title: "Your account",
    body: [
      "Give accurate details, keep your password private, and tell your workspace administrators if you think someone else has used your account.",
      "Workspace administrators decide who can join, what each role can do, and which integrations are connected.",
    ],
  },
  {
    title: "Your content",
    body: [
      "Your student body keeps ownership of the records it puts into Quorum. You allow us to store and process that content so we can provide the service.",
      "Only add people's personal information if your student body is allowed to hold it and has told them how it will be used.",
    ],
  },
  {
    title: "Payments and dues",
    body: [
      "Dues and contributions are owed to the student body that collects them, not to Quorum. Online payments are handled by a third-party payment provider, whose own terms also apply.",
      "Money paid online is sent to the bank account the student body has given us. The payment provider's charge, and any Quorum fee shown on the online payments page, are taken from each payment first. Officers must only add an account the student body is allowed to use.",
      "Questions about an amount, a refund, or a payment record should go to the student body first.",
    ],
  },
  {
    title: "AI-assisted features",
    body: [
      "AI-drafted minutes and report summaries can contain mistakes. An officer should check them before they are published or relied on.",
    ],
  },
  {
    title: "Acceptable use",
    body: [
      "Don't use Quorum to break the law, mislead people, send spam, collect money dishonestly, or access another workspace or account without permission.",
      "Don't try to disrupt the service or get around its limits. We may suspend accounts or workspaces that do.",
    ],
  },
  {
    title: "Pricing",
    body: [
      "Quorum is free during early access. We will give notice before introducing paid plans, and you will not be charged without agreeing to a plan.",
    ],
  },
  {
    title: "Ending use",
    body: [
      "You can stop using Quorum at any time. The Privacy Policy explains how information is kept after that.",
    ],
  },
  {
    title: "Responsibility",
    body: [
      "Quorum is provided as it is, without a promise that it will be free of errors. Keep your own copy of records your student body can't afford to lose.",
      "Nothing in these terms removes rights that the law says cannot be removed.",
    ],
  },
  {
    title: "Changes",
    body: [
      "We may update these terms and will change the date above when we do. If you keep using Quorum after an update, the new terms apply.",
    ],
  },
];

export default function TermsPage() {
  return (
    <main className="legal-shell">
      <nav className="stitch-nav">
        <div className="stitch-nav-inner">
          <Link href="/" className="stitch-logo" aria-label="Quorum home">
            <BrandWordmark />
          </Link>
          <div className="stitch-actions">
            <ThemeToggle />
            <Link href="/login" className="stitch-login">
              Login
            </Link>
            <Link href="/register" className="stitch-join">
              Join Quorum
            </Link>
          </div>
        </div>
      </nav>

      <section className="legal-page">
        <div className="legal-page-head">
          <p className="stitch-badge">Terms of service</p>
          <h1>Terms of Service</h1>
          <p>
            These terms cover the use of Quorum by student bodies, their officers, and their members.
          </p>
          <p className="legal-meta">Last updated: December 30, 2026</p>
        </div>

        <div className="legal-section-list">
          {termsSections.map((section) => (
            <section key={section.title} className="legal-section">
              <h2>{section.title}</h2>
              {section.body.map((paragraph) => (
                <p key={paragraph}>{paragraph}</p>
              ))}
            </section>
          ))}
        </div>

        <div className="legal-actions">
          <Link href="/" className="stitch-hero-secondary">
            Back to home
          </Link>
          {SUPPORT_EMAIL ? (
            <a href={`mailto:${SUPPORT_EMAIL}`} className="stitch-hero-primary">
              Contact support
            </a>
          ) : null}
        </div>
      </section>
    </main>
  );
}
