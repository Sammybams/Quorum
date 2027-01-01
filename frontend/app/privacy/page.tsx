import Link from "next/link";

import BrandWordmark from "@/components/brand-wordmark";
import ThemeToggle from "@/components/theme-toggle";
import { SUPPORT_EMAIL } from "@/lib/support";

export const metadata = {
  title: "Privacy Policy | Quorum",
  description: "Privacy policy for Quorum, the student body operating system.",
};

const policySections = [
  {
    title: "Information we collect",
    body: [
      "Quorum collects the account, workspace, and operational information needed to run student-body administration. This can include names, email addresses, phone numbers, web addresses, member records, meeting notes, event RSVPs, financial records, and invitation activity.",
      "If a student body accepts online payments, we store its bank account details and share them with our payment provider so it can be paid. The account name and bank are shown to people who are about to pay.",
      "If a student body asks for the Verified badge, we keep what we checked, including any documents and the names of people who confirmed it. Only the Quorum team can open these. The public sees which kinds of check were done, the school, the date and a short note.",
      "We also collect technical information needed to secure and operate the service, such as authentication tokens, audit timestamps, browser metadata, and usage logs.",
    ],
  },
  {
    title: "How we use your information",
    body: [
      "We use your information to provide Quorum features, including account access, workspace administration, member invitations, event operations, fundraising workflows, dues tracking, budgeting, and announcements.",
      "When enabled by a workspace administrator, Quorum can use connected integrations such as Google Workspace and Fireflies to create meeting links, retrieve transcripts, and send invitations from the connected account.",
      "An email service delivers the emails Quorum sends, such as password resets and invitations. It receives the address and the message, only so it can deliver them.",
    ],
  },
  {
    title: "Google user data",
    body: [
      "If a workspace administrator connects Google Workspace, Quorum only uses the granted Google data and scopes to support the features the administrator has chosen to enable. These features may include sending invitations through Gmail, creating calendar events and Google Meet links, and reading transcript documents required for meeting minutes workflows.",
      "People who schedule meetings, give out tasks, invite members or publish announcements can also connect their own Google account. Quorum uses it only to create, change and cancel the calendar events and Google Meet links for meetings they schedule in Quorum, to invite the people they choose, to read the transcripts and list of people who joined those meetings when asked, and to send the messages they ask for in Quorum: tasks they give, announcements, invitations and meeting notices. Quorum can't read their inbox.",
      "Quorum does not sell Google user data, does not use it for advertising, and does not transfer it to third parties except as necessary to provide the requested product functionality or to comply with the law.",
      "Quorum's use and transfer of information received from Google APIs adheres to the Google API Services User Data Policy, including the Limited Use requirements.",
      "Google user data is used only for the active workspace connection and can be disconnected by an authorized workspace administrator from the Integrations settings page. A personal Google account can be disconnected by its owner under Your Google account in the profile menu.",
    ],
  },
  {
    title: "AI-assisted features",
    body: [
      "Quorum may process meeting transcripts, notes, workspace figures, and other workspace content through configured AI services to generate summaries, minutes, action items, and report summaries. These features are used only to provide workspace functionality requested by the user.",
      "Workspace administrators are responsible for deciding what content is uploaded into Quorum and what integrations are enabled for their workspace.",
    ],
  },
  {
    title: "Data sharing and retention",
    body: [
      "We do not sell personal information. We may share data with subprocessors and infrastructure providers that help us operate Quorum, such as cloud hosting, authentication, payment, email, and AI service providers, strictly for service delivery purposes.",
      "We retain information for as long as needed to provide the service, meet legal obligations, resolve disputes, and enforce agreements. Workspace administrators may request deletion or disconnection of integrations where supported.",
    ],
  },
  {
    title: SUPPORT_EMAIL ? "Security and contact" : "Security",
    body: [
      "We use reasonable administrative, technical, and organizational measures to protect data processed through Quorum. No method of transmission or storage is perfectly secure, so we cannot guarantee absolute security.",
      ...(SUPPORT_EMAIL
        ? [`For privacy questions, support requests, or data-related concerns, contact ${SUPPORT_EMAIL}.`]
        : []),
    ],
  },
];

export default function PrivacyPage() {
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
          <p className="stitch-badge">Privacy policy</p>
          <h1>Privacy Policy</h1>
          <p>
            This page explains how Quorum collects, uses, and protects information across workspace administration,
            member operations, integrations, and AI-assisted workflows.
          </p>
          <p className="legal-meta">Last updated: December 30, 2026</p>
        </div>

        <div className="legal-section-list">
          {policySections.map((section) => (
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
