/** A page of a list endpoint: `?limit=&offset=` in, `{ items, total, limit, offset }` out. */
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export const PAGE_SIZE = 50;

type SearchParams = Record<string, string | string[] | undefined>;

export function firstParam(searchParams: SearchParams | undefined, key: string): string {
  const value = searchParams?.[key];
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
}

/** The 1-based page number from `?page=`, never below 1. */
export function pageNumber(searchParams: SearchParams | undefined): number {
  const value = Number.parseInt(firstParam(searchParams, "page"), 10);
  return Number.isFinite(value) && value > 1 ? value : 1;
}

/** `limit=…&offset=…` (plus any extra filters) for a 1-based page. */
export function pageQuery(page: number, extra: Record<string, string | undefined> = {}, size = PAGE_SIZE): string {
  const params = new URLSearchParams({ limit: String(size), offset: String((page - 1) * size) });
  for (const [key, value] of Object.entries(extra)) {
    if (value) params.set(key, value);
  }
  return params.toString();
}
