"use client";

import { useLatestVersion } from "@/lib/use-latest-version";

import "./globals.css";

/** The last resort, when even the page's frame failed. It can't rely on anything else loading. */
export default function GlobalError({ error }: { error: Error }) {
  const updating = useLatestVersion(error);
  return (
    <html lang="en" data-theme="light">
      <body>
        <main className="page-problem-screen">
          <section className="page-problem" role="alert">
            <h1>{updating ? "Getting the latest version" : "We couldn't load this page"}</h1>
            <p>{updating ? "The page will be back in a moment." : "Something went wrong on our side. Your information is safe."}</p>
            <div className="page-problem-actions">
              <button type="button" className="btn-primary" onClick={() => window.location.reload()}>
                Try again
              </button>
            </div>
          </section>
        </main>
      </body>
    </html>
  );
}
