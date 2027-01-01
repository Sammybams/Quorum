"use client";

import "./globals.css";

/** The last resort, when even the page's frame failed. It can't rely on anything else loading. */
export default function GlobalError() {
  return (
    <html lang="en" data-theme="light">
      <body>
        <main className="page-problem-screen">
          <section className="page-problem" role="alert">
            <h1>We couldn&apos;t load this page</h1>
            <p>Something went wrong on our side. Your information is safe.</p>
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
