"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, startTransition, useCallback, useEffect, useState } from "react";

import { FORBIDDEN, MISSING, OFFLINE, UNAVAILABLE } from "@/lib/upstream";
import { useLatestVersion } from "@/lib/use-latest-version";

const EVERY = 5000;
const GIVE_UP_AFTER = 120_000;
// Outside the component: each failed try shows this screen afresh.
let waitingSince = 0;
let lastTry = 0;

/** What people see when a page can't be shown: what happened, and what to do next. */
export function PageProblem({ icon, title, children, actions }: { icon: string; title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="page-problem" role="alert">
      <span className="material-symbols-outlined" aria-hidden="true">
        {icon}
      </span>
      <h1>{title}</h1>
      <p>{children}</p>
      {actions ? <div className="page-problem-actions">{actions}</div> : null}
    </section>
  );
}

/** For error.tsx files. While the server wakes up, it keeps trying so nobody has to. */
export function LoadProblem({ digest, error, reset, actions }: { digest?: string; error?: Error; reset?: () => void; actions?: ReactNode }) {
  const updating = useLatestVersion(error);
  const router = useRouter();
  const [givenUp, setGivenUp] = useState(false);
  const unavailable = digest === UNAVAILABLE;

  const retry = useCallback(() => {
    lastTry = Date.now();
    // Only a failed request can be put right in place. Anything else needs the page loaded afresh.
    if (!reset || !unavailable) {
      window.location.reload();
      return;
    }
    // reset alone redraws the same failure; the page also has to be fetched again.
    startTransition(() => {
      router.refresh();
      reset();
    });
  }, [reset, router, unavailable]);

  useEffect(() => {
    if (!unavailable) return;
    if (Date.now() - lastTry > 60_000) waitingSince = Date.now();
    const timer = window.setInterval(() => {
      if (Date.now() - waitingSince > GIVE_UP_AFTER) {
        window.clearInterval(timer);
        setGivenUp(true);
      } else {
        retry();
      }
    }, EVERY);
    return () => window.clearInterval(timer);
  }, [unavailable, retry]);

  if (updating) {
    return (
      <PageProblem icon="refresh" title="Getting the latest version">
        Quorum was updated while this was open. The page will be back in a moment.
      </PageProblem>
    );
  }
  if (digest === FORBIDDEN) {
    return (
      <PageProblem icon="lock" title="You don't have access to this page" actions={actions}>
        Your role here doesn&apos;t include it. If you need it, ask the person who manages your workspace.
      </PageProblem>
    );
  }
  if (digest === MISSING) {
    return (
      <PageProblem icon="search_off" title="We couldn't find that" actions={actions}>
        It may have been deleted, or it belongs to a workspace you&apos;re not in.
      </PageProblem>
    );
  }
  const again = (
    <button type="button" className="btn-primary" onClick={retry}>
      Try again
    </button>
  );
  if (unavailable && !givenUp) {
    return (
      <PageProblem icon="hourglass_top" title="Quorum is starting up" actions={again}>
        This can take up to a minute. The page will open by itself, so you can leave it here.
      </PageProblem>
    );
  }
  if (digest === OFFLINE) {
    return (
      <PageProblem icon="wifi_off" title="We couldn't reach Quorum" actions={again}>
        Check your internet connection, then try again.
      </PageProblem>
    );
  }
  return (
    <PageProblem icon="error" title="We couldn't load this page" actions={<>{again}{actions}</>}>
      {unavailable ? "Quorum isn't answering right now. Your information is safe. Try again in a few minutes." : "Something went wrong on our side. Your information is safe. Try again, and if it keeps happening, come back a little later."}
    </PageProblem>
  );
}
