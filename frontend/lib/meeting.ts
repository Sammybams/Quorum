// Meeting times are stored like event times: the time on the clock where the meeting is.
import { eventDateParts, eventTypeLabel, parseEventStart } from "./event-format";

export type Meeting = {
  id: number;
  title: string;
  meeting_type: string;
  scheduled_for: string;
  duration_minutes: number;
  venue?: string | null;
  virtual_link?: string | null;
  virtual_link_provider?: string | null;
  status: string;
  minutes_state: "none" | "drafting" | "draft" | "published";
};

export type ActionItem = {
  id: number;
  description: string;
  assigned_to_member_id?: number | null;
  assigned_to_name?: string | null;
  due_date?: string | null;
  status: string;
};

export type Minutes = {
  summary?: string | null;
  content?: string | null;
  attendance_summary?: string | null;
  decisions: string[];
  ai_status: string;
  generated_by_model?: string | null;
  generation_error?: string | null;
  published_at?: string | null;
};

export type MeetingDetail = Meeting & {
  calendar_event_link?: string | null;
  scheduling_warning?: string | null;
  agenda: string[];
  transcript?: string | null;
  minutes?: Minutes | null;
  action_items: ActionItem[];
  invite_members: boolean;
  invitees: { member_id: number; name: string }[];
  guest_emails: string[];
  guest_count: number;
  /** Who was there. Null until a call, a transcript or a person says. */
  present?: { member_id: number; name: string }[] | null;
  present_others: string[];
  attendance_source?: "manual" | "google_meet" | "fireflies" | "transcript" | null;
  attendance_line?: string | null;
  on_google: boolean;
  can_manage: boolean;
  can_publish: boolean;
};

export type MeetingTools = {
  google_connected: boolean;
  google_calendar: boolean;
  google_email?: string | null;
  my_google_calendar: boolean;
  my_google_email?: string | null;
  can_connect_google: boolean;
  is_demo: boolean;
  fireflies_connected: boolean;
  my_google_gmail: boolean;
  /** This person's messages can be emailed, and the Gmail they go out from (null means Quorum's own address). */
  email_invites: boolean;
  email_from?: string | null;
  ai_ready: boolean;
};

export const MEETING_TYPES: Record<string, string> = {
  general: "General meeting",
  executive: "Executive meeting",
  committee: "Committee meeting",
  emergency: "Emergency meeting",
};

export function meetingTypeLabel(value: string) {
  return MEETING_TYPES[value] || eventTypeLabel(value);
}

export function durationLabel(minutes: number) {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours ? `${hours} hour${hours > 1 ? "s" : ""}` : "", rest ? `${rest} minutes` : ""].filter(Boolean).join(" ");
}

export function meetingWhen(meeting: Pick<Meeting, "scheduled_for" | "duration_minutes">) {
  const parts = eventDateParts(meeting.scheduled_for);
  const start = parseEventStart(meeting.scheduled_for);
  if (!parts || !start) return null;
  const end = new Date(start.date.getTime() + meeting.duration_minutes * 60_000);
  const clock = (date: Date) =>
    date.toLocaleString("en-GB", { timeZone: "UTC", hour: "numeric", minute: "2-digit", hour12: true }).replace(" ", "\u202f");
  const now = Date.now() + 3_600_000; // West Africa Time, like the stored times
  const today = new Date(now).toISOString().slice(0, 10) === meeting.scheduled_for.slice(0, 10);
  return {
    ...parts,
    hours: `${clock(start.date)} to ${clock(end)}`,
    phase: end.getTime() < now ? ("over" as const) : start.date.getTime() <= now ? ("now" as const) : ("ahead" as const),
    today,
  };
}

export function meetingStatus(meeting: Meeting): { label: string; tone: string } {
  if (meeting.status === "cancelled") return { label: "Cancelled", tone: "danger" };
  if (meeting.minutes_state === "published") return { label: "Minutes published", tone: "ok" };
  if (meeting.minutes_state === "drafting") return { label: "Drafting minutes", tone: "pending" };
  if (meeting.minutes_state === "draft") return { label: "Minutes in draft", tone: "pending" };
  const when = meetingWhen(meeting);
  if (when?.phase === "now") return { label: "Happening now", tone: "ok" };
  if (when?.phase === "ahead") return { label: when.today ? "Today" : "Upcoming", tone: "info" };
  return { label: "No minutes yet", tone: "" };
}

/** Where people go: the room, online, or both. */
export function meetingPlace(meeting: Pick<Meeting, "venue" | "virtual_link">) {
  if (!meeting.virtual_link) return meeting.venue || "";
  return meeting.venue ? `${meeting.venue} and online` : "Online";
}

export function linkName(url: string) {
  const host = (() => {
    try {
      return new URL(url).hostname;
    } catch {
      return "";
    }
  })();
  if (host.endsWith("meet.google.com")) return "Google Meet";
  if (host.endsWith("zoom.us")) return "Zoom";
  if (host.endsWith("teams.microsoft.com") || host.endsWith("teams.live.com")) return "Microsoft Teams";
  return host.replace(/^www\./, "") || "Meeting link";
}

/** The headings every set of minutes follows, whether AI or a person writes them. */
export function minutesOutline(meeting: MeetingDetail) {
  const names = [...(meeting.present || []).map((person) => person.name), ...meeting.present_others];
  const points = (items: string[]) => (items.length ? items : [""]).map((item) => `- ${item}`).join("\n");
  const attendance = meeting.attendance_line ? [meeting.attendance_line, ...(names.length ? [`Present: ${names.join(", ")}.`] : [])] : [];
  return [
    `## Attendance\n${points(attendance)}`,
    `## Agenda\n${points(meeting.agenda)}`,
    `## Discussion\n${points(meeting.agenda.map((item) => `${item}: `))}`,
    "## Decisions\n- ",
    "## Next steps\n- ",
  ].join("\n\n");
}

/** Take out headings nobody filled in. */
export function tidyMinutes(text: string) {
  return text
    .split(/(?=^## )/m)
    .map((part) => part.split("\n").filter((line) => !/^\s*[-*•]\s*$/.test(line)).join("\n").trim())
    .filter((part) => part && !/^## [^\n]*$/.test(part))
    .join("\n\n");
}

/** A message for the page we're about to open. */
export const MEETING_FLASH = "quorum-meeting-flash";
