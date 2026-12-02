// Event start times are stored as wall-clock strings ("2026-05-11 18:00", sometimes date only),
// meaning local time at the venue. Parse the parts ourselves and format in UTC so the server
// (UTC on Vercel) and the browser always show the same day and time.

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export const DEFAULT_EVENT_TIME_ZONE = "Africa/Lagos";
const DEFAULT_DURATION_MINUTES = 120;

export type EventStart = { date: Date; hasTime: boolean };

export function parseEventStart(raw: string | null | undefined): EventStart | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec((raw || "").trim());
  if (!match) return null;
  const [, y, mo, d, h, mi] = match;
  const date = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d), Number(h || 0), Number(mi || 0)));
  return Number.isNaN(date.getTime()) ? null : { date, hasTime: h !== undefined };
}

function fmt(date: Date, options: Intl.DateTimeFormatOptions) {
  return date.toLocaleString("en-GB", { timeZone: "UTC", ...options });
}

export function eventDateParts(raw: string) {
  const start = parseEventStart(raw);
  if (!start) return null;
  const { date, hasTime } = start;
  return {
    month: fmt(date, { month: "short" }).toUpperCase(),
    day: fmt(date, { day: "numeric" }),
    weekday: fmt(date, { weekday: "long" }),
    longDate: fmt(date, { weekday: "long", day: "numeric", month: "long", year: "numeric" }),
    shortDate: fmt(date, { weekday: "short", day: "numeric", month: "short" }),
    time: hasTime ? fmt(date, { hour: "numeric", minute: "2-digit", hour12: true }).replace(" ", "\u202f") : null,
    endTime: hasTime
      ? fmt(new Date(date.getTime() + DEFAULT_DURATION_MINUTES * 60_000), { hour: "numeric", minute: "2-digit", hour12: true }).replace(" ", "\u202f")
      : null,
    // Wall-clock times are treated as West Africa Time (UTC+1), Quorum's default.
    isPast: date.getTime() + (hasTime ? DEFAULT_DURATION_MINUTES * 60_000 : 24 * 3_600_000) < Date.now() + 3_600_000,
  };
}

export function eventTypeLabel(value: string | null | undefined) {
  const text = (value || "event").replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Covers uploaded to Quorum are stored as API paths ("/public/events/1/cover?v=…"). */
export function coverUrl(thumbnailUrl: string | null | undefined): string | null {
  if (!thumbnailUrl) return null;
  if (thumbnailUrl.startsWith("/")) return `${API_BASE_URL}${thumbnailUrl}`;
  return /^https?:\/\//.test(thumbnailUrl) ? thumbnailUrl : null;
}

// Generated posters for events without a cover: a stable palette picked from the slug.
const POSTER_PALETTES = [
  ["#1b3fbf", "#5b8cff", "#ffd36e"],
  ["#5b1fa8", "#c264ff", "#7ef0d4"],
  ["#0f6b5c", "#2fc6a0", "#ffe58a"],
  ["#a3321c", "#ff8a4c", "#ffe2b8"],
  ["#14213d", "#3d5a98", "#fca311"],
  ["#7a1747", "#e0457b", "#ffd0e0"],
];

export function posterPalette(seed: string) {
  let hash = 0;
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  const [deep, bright, accent] = POSTER_PALETTES[hash % POSTER_PALETTES.length];
  return { deep, bright, accent };
}

// ---- Add to calendar ------------------------------------------------------------------------

function stamp(date: Date, hasTime: boolean) {
  const iso = date.toISOString().replace(/[-:]/g, "").slice(0, 15); // 20260511T180000
  return hasTime ? iso : iso.slice(0, 8);
}

// West Africa Time is UTC+1 all year (no daylight saving).
const WAT_OFFSET_MS = 60 * 60_000;

function calendarRange(raw: string, inUtc = false) {
  const start = parseEventStart(raw);
  if (!start) return null;
  const shift = inUtc && start.hasTime ? WAT_OFFSET_MS : 0;
  const begin = new Date(start.date.getTime() - shift);
  const end = start.hasTime
    ? new Date(begin.getTime() + DEFAULT_DURATION_MINUTES * 60_000)
    : new Date(begin.getTime() + 24 * 60 * 60_000);
  const suffix = shift ? "Z" : "";
  return { start: stamp(begin, start.hasTime) + suffix, end: stamp(end, start.hasTime) + suffix };
}

type CalendarEvent = { title: string; starts_at: string; venue?: string | null; description?: string | null; url: string };

export function googleCalendarUrl(event: CalendarEvent) {
  const range = calendarRange(event.starts_at);
  if (!range) return null;
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: event.title,
    dates: `${range.start}/${range.end}`,
    ctz: DEFAULT_EVENT_TIME_ZONE,
    details: [event.description, event.url].filter(Boolean).join("\n\n"),
    location: event.venue || "",
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function icsEscape(text: string) {
  return text.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
}

export function icsFile(event: CalendarEvent & { uid: string }) {
  // UTC times: Outlook and some phone calendars ignore a TZID without a VTIMEZONE block.
  const range = calendarRange(event.starts_at, true);
  if (!range) return null;
  const tz = range.start.length > 8 ? "" : ";VALUE=DATE";
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Quorum//Events//EN",
    "BEGIN:VEVENT",
    `UID:${event.uid}`,
    `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, "").slice(0, 15)}Z`,
    `DTSTART${tz}:${range.start}`,
    `DTEND${tz}:${range.end}`,
    `SUMMARY:${icsEscape(event.title)}`,
    event.venue ? `LOCATION:${icsEscape(event.venue)}` : "",
    `DESCRIPTION:${icsEscape([event.description, event.url].filter(Boolean).join("\n\n"))}`,
    `URL:${event.url}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ].filter(Boolean);
  return lines.join("\r\n");
}

/** Split a stored start ("2026-05-11 18:00") into date and time inputs for editing. */
export function splitEventStart(raw: string | null | undefined) {
  const match = /^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?/.exec((raw || "").trim());
  return { date: match?.[1] || "", time: match?.[2] || "" };
}

// ---- Cover upload ---------------------------------------------------------------------------

/** Downscale a picked image in the browser (max 1600px, JPEG) so uploads stay small. */
export async function prepareCoverImage(file: File): Promise<string> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type)) throw new Error("Use a JPG, PNG or WebP image.");
  if (file.size > 15 * 1024 * 1024) throw new Error("That image is too large. Pick one under 15 MB.");
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Your browser couldn't process that image.");
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.85);
}
