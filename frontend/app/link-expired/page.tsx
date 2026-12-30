import Link from "next/link";
import { headers } from "next/headers";

const APP_URL = process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000";

export default async function LinkExpiredPage(props: { searchParams: Promise<{ slug?: string }> }) {
  const searchParams = await props.searchParams;
  const slug = searchParams.slug;
  const host = (await headers()).get("host") || APP_URL.replace(/^https?:\/\//, "");

  return (
    <main className="public-page expired-page">
      <div className="expired-card">
        <span className="material-symbols-outlined expired-icon" aria-hidden="true">
          link_off
        </span>
        <h1>This link has expired</h1>
        {slug ? (
          <p className="muted">
            <strong>{host}/{slug}</strong> is no longer active.
          </p>
        ) : null}
        <p>The organisation that shared this link may have updated or removed it.</p>
        <Link href="/" className="btn-primary">
          Go to Quorum
        </Link>
      </div>
    </main>
  );
}
