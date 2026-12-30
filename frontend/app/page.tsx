import Link from "next/link";

import BrandWordmark from "@/components/brand-wordmark";
import ThemeToggle from "@/components/theme-toggle";
import WakeServer from "@/components/wake-server";
import { SUPPORT_EMAIL } from "@/lib/support";

const valueCards = [
  {
    title: "Leadership ops",
    text: "One workspace for member records, meetings, events, finances, and announcements.",
  },
  {
    title: "Member clarity",
    text: "Give members one public page for notices, events, RSVP links, and fundraising progress.",
  },
  {
    title: "Finance control",
    text: "Track dues, campaign inflows, budgets, and reporting without spreadsheet drift.",
  },
  {
    title: "AI assistance",
    text: "Use AI to turn transcripts into minutes and action items that leaders can actually work from.",
  },
];

// Only list what exists today. Paid plans go here once workspaces can subscribe to them.
const earlyAccessFeatures = [
  "Member records, invitations, and custom roles",
  "Dues tracking and payment records",
  "Events with shareable RSVP links",
  "Meetings, agendas, and minutes",
  "Budgets and fundraising campaigns",
  "Announcements and a public portal page",
  "Short links with click analytics",
  "A monthly allowance of AI-drafted minutes and reports",
];

const workflowCards = [
  {
    title: "Fundraising cockpit",
    eyebrow: "Campaigns",
    stats: [
      { label: "Raised", value: "₦742k" },
      { label: "Goal", value: "₦1.2m" },
      { label: "Contributors", value: "48" },
    ],
    items: ["Track streams and donation links", "Review contribution ledger", "Monitor campaign pace in real time"],
  },
  {
    title: "Meetings to minutes",
    eyebrow: "Meetings",
    stats: [
      { label: "Agenda items", value: "8" },
      { label: "Attendees", value: "14" },
      { label: "Actions", value: "6" },
    ],
    items: ["Set the agenda and record attendance", "Sync transcript from integrations", "Publish AI-drafted minutes"],
  },
  {
    title: "Member operations",
    eyebrow: "Members",
    stats: [
      { label: "Active", value: "326" },
      { label: "Pending", value: "24" },
      { label: "Paid dues", value: "71%" },
    ],
    items: ["Invite officers from Gmail", "Track status and role ownership", "See who has paid their dues"],
  },
];

const resourceCards = [
  {
    title: "Set up your workspace",
    text: "Create the organisation, connect Google, invite officers, and start from a clean admin workspace.",
  },
  {
    title: "Meetings to minutes",
    text: "Run a meeting, sync or paste a transcript, and publish AI-drafted minutes with action items.",
  },
  {
    title: "Treasury workflows",
    text: "Keep dues, campaigns, budget lines, and contribution records in one place.",
  },
  {
    title: "AI audit report",
    text: "Generate an end-of-period report with weighted scoring, executive summary, category verdicts, and handover recommendations.",
  },
];

export default function HomePage() {
  return (
    <main className="stitch-landing">
      <WakeServer />
      <nav className="stitch-nav">
        <div className="stitch-nav-inner">
          <Link href="/" className="stitch-logo" aria-label="Quorum home">
            <BrandWordmark />
          </Link>
          <div className="stitch-links">
            <a href="#features">Features</a>
            <a href="#solutions">Solutions</a>
            <a href="#pricing">Pricing</a>
            <a href="#resources">Resources</a>
          </div>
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

      <header className="stitch-hero stitch-section" id="features">
        <div>
          <p className="stitch-badge">Student body operating system</p>
          <h1>
            Where student bodies <span>get things done.</span>
          </h1>
          <p>
            Run members, meetings, dues, budgets, campaigns, links, and announcements from one structured workspace
            designed for campus leadership teams.
          </p>
          <div className="stitch-hero-ctas">
            <Link href="/register" className="stitch-hero-primary">
              Start a workspace
            </Link>
            <a href="#pricing" className="stitch-hero-secondary">
              View pricing
            </a>
          </div>
        </div>
        <div className="stitch-hero-art">
          <article className="stitch-app-window">
            <header className="stitch-app-window-top">
              <div>
                <strong>Example workspace</strong>
                <span>Engineering Faculty Council · sample data</span>
              </div>
              <div className="stitch-window-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
            </header>
            <div className="stitch-app-window-body">
              <aside className="stitch-app-nav">
                <span className="active">Dashboard</span>
                <span>Members</span>
                <span>Meetings</span>
                <span>Campaigns</span>
                <span>Budgets</span>
              </aside>
              <div className="stitch-app-main">
                <div className="stitch-app-stats">
                  <article>
                    <small>Members</small>
                    <strong>326</strong>
                  </article>
                  <article>
                    <small>Paid dues</small>
                    <strong>71%</strong>
                  </article>
                  <article>
                    <small>Open actions</small>
                    <strong>12</strong>
                  </article>
                </div>
                <div className="stitch-app-panels">
                  <article className="stitch-app-panel">
                    <div className="stitch-app-panel-head">
                      <strong>Campaign progress</strong>
                      <span>₦742k / ₦1.2m</span>
                    </div>
                    <div className="stitch-progress-track">
                      <span style={{ width: "62%" }} />
                    </div>
                    <ul>
                      <li>Donations link active</li>
                      <li>3 funding streams attached</li>
                      <li>48 confirmed contributors</li>
                    </ul>
                  </article>
                  <article className="stitch-app-panel">
                    <div className="stitch-app-panel-head">
                      <strong>Minutes assistant</strong>
                      <span>AI ready</span>
                    </div>
                    <div className="stitch-mini-chart">
                      <span style={{ height: "36%" }} />
                      <span style={{ height: "56%" }} />
                      <span style={{ height: "74%" }} />
                      <span style={{ height: "100%" }} />
                      <span style={{ height: "68%" }} />
                    </div>
                    <ul>
                      <li>Transcript synced</li>
                      <li>6 action items extracted</li>
                      <li>Minutes published to officers</li>
                    </ul>
                  </article>
                </div>
              </div>
            </div>
          </article>
        </div>
      </header>

      <section className="stitch-values stitch-section" id="solutions">
        <div className="stitch-intro">
          <h2>Designed for impact, not admin clutter.</h2>
          <p>
            Quorum brings CRM-like structure to student leadership: cleaner workflows, clearer permissions, and
            better visibility across the whole body.
          </p>
        </div>

        <div className="stitch-value-grid">
          {valueCards.map((item) => (
            <article key={item.title} className="stitch-value-card">
              <h3>{item.title}</h3>
              <p>{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="stitch-showcase stitch-section">
        <div className="stitch-intro">
          <p className="eyebrow">Inside the product</p>
          <h2>See how the work fits together.</h2>
          <p>
            Fundraising, meetings, and member administration in one system. The figures below are examples.
          </p>
        </div>
        <div className="stitch-showcase-grid">
          {workflowCards.map((card) => (
            <article key={card.title} className="stitch-preview-card">
              <div className="stitch-preview-top">
                <p className="eyebrow">{card.eyebrow}</p>
                <h3>{card.title}</h3>
              </div>
              <div className="stitch-preview-stats">
                {card.stats.map((stat) => (
                  <div key={stat.label}>
                    <small>{stat.label}</small>
                    <strong>{stat.value}</strong>
                  </div>
                ))}
              </div>
              <ul className="stitch-preview-list">
                {card.items.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </section>

      <section className="stitch-pricing stitch-section" id="pricing">
        <div className="stitch-intro">
          <p className="eyebrow">Pricing</p>
          <h2>Free during early access.</h2>
          <p>
            Quorum is new, and student bodies can use it for free while we build it with them. We&apos;ll give notice
            before introducing paid plans.
          </p>
        </div>
        <div className="stitch-pricing-grid is-single">
          <article className="stitch-pricing-card blue">
            <div className="stitch-pricing-band" aria-hidden="true" />
            <p className="stitch-plan-name">Early access</p>
            <h3>Free</h3>
            <p className="stitch-plan-cadence">No card needed</p>
            <ul className="stitch-plan-features">
              {earlyAccessFeatures.map((feature) => (
                <li key={feature}>{feature}</li>
              ))}
            </ul>
            <Link href="/register" className="stitch-hero-primary">
              Start a workspace
            </Link>
          </article>
        </div>
      </section>

      <section className="stitch-resources stitch-section" id="resources">
        <div className="stitch-intro">
          <h2>From setup to handover.</h2>
          <p>What a leadership team does in Quorum across a session.</p>
        </div>
        <div className="stitch-resource-grid">
          {resourceCards.map((item) => (
            <article key={item.title} className="stitch-value-card">
              <h3>{item.title}</h3>
              <p>{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <footer className="stitch-footer">
        <div>
          <BrandWordmark className="footer-logo" />
          <p>© 2026 Quorum Student Systems. Empowering student leadership.</p>
        </div>
        <div>
          <Link href="/terms">Terms</Link>
          <Link href="/privacy">Privacy</Link>
          {SUPPORT_EMAIL ? <a href={`mailto:${SUPPORT_EMAIL}`}>Support</a> : null}
        </div>
      </footer>
    </main>
  );
}
