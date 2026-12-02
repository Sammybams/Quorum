"use client";

import { googleCalendarUrl, icsFile } from "@/lib/event-format";

type Props = {
  title: string;
  slug: string;
  startsAt: string;
  venue?: string | null;
  description?: string | null;
  /** Public page path, e.g. /efc/e/dinner */
  path: string;
  compact?: boolean;
};

export default function AddToCalendar({ title, slug, startsAt, venue, description, path, compact = false }: Props) {
  const details = { title, starts_at: startsAt, venue, description };

  function pageUrl() {
    return `${window.location.origin}${path}`;
  }

  function openGoogle() {
    const url = googleCalendarUrl({ ...details, url: pageUrl() });
    if (url) window.open(url, "_blank", "noopener,noreferrer");
  }

  function downloadIcs() {
    const content = icsFile({ ...details, url: pageUrl(), uid: `${slug}@quorum` });
    if (!content) return;
    const href = URL.createObjectURL(new Blob([content], { type: "text/calendar;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = href;
    link.download = `${slug}.ics`;
    link.click();
    URL.revokeObjectURL(href);
  }

  return (
    <div className={`add-to-calendar ${compact ? "is-compact" : ""}`}>
      {compact ? null : <span className="add-to-calendar-label">Add to calendar</span>}
      <div className="add-to-calendar-buttons">
        <button type="button" onClick={openGoogle}>
          <span className="material-symbols-outlined" aria-hidden="true">
            calendar_add_on
          </span>
          Google
        </button>
        <button type="button" onClick={downloadIcs}>
          <span className="material-symbols-outlined" aria-hidden="true">
            download
          </span>
          Apple / Outlook
        </button>
      </div>
    </div>
  );
}
