// Plain words for the codes the server stores.
const TASK_STATUS: Record<string, { label: string; tone: string }> = {
  todo: { label: "To do", tone: "" },
  open: { label: "To do", tone: "" },
  in_progress: { label: "In progress", tone: "pending" },
  blocked: { label: "Blocked", tone: "danger" },
  done: { label: "Done", tone: "ok" },
  completed: { label: "Done", tone: "ok" },
  cancelled: { label: "Cancelled", tone: "" },
};

/** "needs_review" → "Needs review" */
export function words(value: string | null | undefined) {
  const text = (value || "").replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function taskStatus(value: string) {
  return TASK_STATUS[value] || { label: words(value), tone: "" };
}

/** "2027-01-04" → "Mon 4 Jan" */
export function shortDay(value: string | null | undefined) {
  if (!value) return null;
  const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
}

/** "Ada Chioma Obi" → "AO" */
export function initials(name: string) {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}
