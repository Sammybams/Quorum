"use client";

import { useEffect, useState } from "react";

const KEY = "quorum-reloaded-at";

/**
 * A tab left open while Quorum is updated asks for files that no longer exist, and the page breaks.
 * Loading it again brings the latest version, so do that by itself. Returns true while it does.
 */
export function useLatestVersion(error: Error | undefined): boolean {
  const missingFiles = Boolean(error && (error.name === "ChunkLoadError" || /loading (css )?chunk|dynamically imported module|importing a module script/i.test(error.message)));
  const [reloading, setReloading] = useState(missingFiles);

  useEffect(() => {
    if (!missingFiles) return;
    try {
      // Once only: if it still fails, the internet or something else is the problem.
      if (Date.now() - Number(window.sessionStorage.getItem(KEY)) < 30_000) {
        setReloading(false);
        return;
      }
      window.sessionStorage.setItem(KEY, String(Date.now()));
    } catch {
      setReloading(false); // without somewhere to remember, this could go round for ever
      return;
    }
    window.location.reload();
  }, [missingFiles]);

  return reloading;
}
