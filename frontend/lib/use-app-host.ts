"use client";

import { useEffect, useState } from "react";

const CONFIGURED_HOST = (process.env.NEXT_PUBLIC_APP_URL || "").replace(/^https?:\/\//, "").replace(/\/+$/, "");

/**
 * Host to display in client components (e.g. "quorum-taupe.vercel.app"). Starts with the configured
 * host, identical on server and client so hydration matches, then switches to the browser's host.
 */
export function useAppHost(): string {
  const [host, setHost] = useState(CONFIGURED_HOST);
  useEffect(() => setHost(window.location.host), []);
  return host;
}
