"use client";

import { useCallback, useState } from "react";

/**
 * For pages that load their data after opening. When that first load fails there is nothing to show,
 * so hand the failure to the nearest error.tsx rather than put a red line above an empty page.
 */
export function usePageFailure() {
  const [failure, setFailure] = useState<Error | null>(null);
  if (failure) throw failure;
  return useCallback((err: unknown) => setFailure(err instanceof Error ? err : new Error("The page didn't load")), []);
}
