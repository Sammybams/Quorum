"use client";

import { useCallback, useEffect, useState } from "react";

import { apiGet } from "./api";
import type { QuorumSession } from "./session";

export type TwoStepStatus = {
  on: boolean;
  /** This person can change where money goes, and online payments are open. */
  required: boolean;
  /** False in the shared demo. */
  available: boolean;
  recovery_codes_left: number;
  /** The owner's email, while it still needs confirming. */
  confirm_email: string | null;
  /** On the Quorum team, so they can give the Verified badge. */
  reviews_associations: boolean;
};

/** What signing in or joining returns: a session, or a request for a code when the account has two-step sign-in. */
export type SignInResult = QuorumSession | { code_needed: true };

export function needsCode(result: SignInResult): result is { code_needed: true } {
  return "code_needed" in result && result.code_needed;
}

/** Matches SENSITIVE in app/two_step.py. */
export function controlsMoney(permissions?: string[]): boolean {
  return Boolean(permissions?.some((item) => item === "billing.manage" || item === "ownership.transfer"));
}

const CHANGED = "quorum-two-step-changed";

/** The signed-in person's two-step sign-in, kept in step across the page. Null until loaded, or if it couldn't be. */
export function useTwoStep(ready = true) {
  const [status, setStatus] = useState<TwoStepStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!ready) return;
    let current = true;
    const load = () =>
      apiGet<TwoStepStatus>("/auth/two-step")
        .then((result) => {
          if (!current) return;
          setStatus(result);
          setFailed(false);
        })
        .catch(() => current && setFailed(true));
    load();
    window.addEventListener(CHANGED, load);
    return () => {
      current = false;
      window.removeEventListener(CHANGED, load);
    };
  }, [ready]);

  const refresh = useCallback(() => window.dispatchEvent(new Event(CHANGED)), []);
  return { status, failed, refresh };
}
