"""Putting meetings on Google Calendar and telling people about them.

A meeting goes on one Google account's calendar: the organiser's own, or the shared one an admin
connected for the workspace. Google then emails the invites. Without Google, Quorum emails members
itself, with a calendar file attached.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import email as mail
from .database import MongoStore, store
from .jobs import run_in_background
from .rate_limit import RateLimited, hit
from .services.google import (
    GoogleIntegrationError,
    access_token_for_integration,
    calendar_available,
    create_calendar_event,
    delete_calendar_event,
    meet_space_name_for_code,
    update_calendar_event,
)

logger = logging.getLogger(__name__)

SHARED = "google_workspace"
FIREFLIES_NOTETAKER_EMAIL = "fred@fireflies.ai"
# Changing any of these is worth telling invited people about.
SHOWN_TO_GUESTS = (
    "title", "scheduled_for", "duration_minutes", "time_zone", "venue", "virtual_link", "agenda",
    "invite_members", "invitee_member_ids", "guest_emails",
)


def own_provider(user_id: int) -> str:
    """How someone's own Google account is filed among a workspace's integrations."""
    return f"google_user:{user_id}"


def google_accounts(db: MongoStore, workspace_id: int, user_id: int) -> dict[str, object]:
    """The connected accounts this person can schedule with: "mine" and "workspace"."""
    found = {}
    for key, provider in (("mine", own_provider(user_id)), ("workspace", SHARED)):
        account = db.find_one("integrations", {"workspace_id": workspace_id, "provider": provider})
        if account and account.get("status") == "connected":
            found[key] = account
    return found


def account_for(db: MongoStore, meeting, user_id: int, choice: str | None = None):
    """The account a meeting is already on, or the best one to use for it."""
    if meeting.get("google_account_id"):
        return db.find_one("integrations", {"id": meeting.google_account_id, "workspace_id": meeting.workspace_id, "status": "connected"})
    accounts = google_accounts(db, meeting.workspace_id, user_id)
    if choice:
        return accounts.get(choice)
    ready = [account for account in accounts.values() if calendar_available(account)]
    return (ready or list(accounts.values()) or [None])[0]


def token_for(db: MongoStore, account) -> str:
    access_token, expires_at = access_token_for_integration(account)
    account["expires_at"] = expires_at
    db.save("integrations", account)
    return access_token


def invited_users(db: MongoStore, meeting) -> list:
    """The invited members who are still in the workspace."""
    query: dict = {"workspace_id": meeting.workspace_id, "status": "active"}
    if not meeting.get("invite_members"):
        chosen = meeting.get("invitee_member_ids") or []
        if not chosen:
            return []
        query["id"] = {"$in": chosen}
    memberships = db.find_many("workspace_members", query)
    users = db.find_by_ids("users", (membership.user_id for membership in memberships))
    return sorted(users.values(), key=lambda user: user.full_name.lower())


def _start(meeting) -> datetime:
    return datetime.fromisoformat(meeting.scheduled_for.replace(" ", "T"))


def is_over(meeting) -> bool:
    end = _start(meeting) + timedelta(minutes=meeting.get("duration_minutes") or 60)
    return end.replace(tzinfo=ZoneInfo(meeting.get("time_zone") or "Africa/Lagos")) < datetime.now(timezone.utc)


def _emails(db: MongoStore, meeting, organiser_email: str) -> list[str]:
    people = {user.email.lower() for user in invited_users(db, meeting) if user.get("email")}
    people |= {address.lower() for address in meeting.get("guest_emails") or []}
    # The demo's made-up people have no inbox.
    return sorted(address for address in people if address != organiser_email.lower() and not address.endswith(".local"))


def _details(meeting) -> dict:
    lines = []
    if meeting.get("virtual_link") and meeting.get("virtual_link_provider") != "google_meet":
        lines += [f"Join: {meeting.virtual_link}", ""]
    if meeting.get("agenda"):
        lines += ["Agenda:", *(f"- {item}" for item in meeting.agenda), ""]
    lines.append("Scheduled from Quorum.")
    own_link = meeting.get("virtual_link") if meeting.get("virtual_link_provider") != "google_meet" else None
    return {
        "title": meeting.title,
        "description": "\n".join(lines),
        "location": meeting.get("venue") or own_link or "",
        "start": _start(meeting),
        "duration_minutes": meeting.get("duration_minutes") or 60,
        "time_zone": meeting.get("time_zone") or "Africa/Lagos",
    }


def _keep_event(db: MongoStore, meeting, event, account, access_token: str) -> None:
    meeting["google_account_id"] = account.id
    meeting["google_event_id"] = event.event_id
    meeting["google_event_link"] = event.html_link
    if event.meet_link and not meeting.get("virtual_link"):
        meeting["virtual_link"] = event.meet_link
        meeting["virtual_link_provider"] = "google_meet"
        if event.meeting_code:
            space_name = meet_space_name_for_code(access_token=access_token, meeting_code=event.meeting_code)
            if space_name:
                meeting["google_space_name"] = space_name


def add_to_google(db: MongoStore, meeting, user_id: int, *, choice: str | None, with_meet: bool, notetaker: bool) -> str | None:
    """Create the calendar event and send its invites. Never raises: returns a sentence to show if it didn't work."""
    account = account_for(db, meeting, user_id, choice)
    if not calendar_available(account):
        return "The meeting is saved, but it isn't on Google Calendar. Connect Google and try again from Edit."
    attendees = _emails(db, meeting, account.get("connected_email") or "")
    if notetaker:
        attendees.append(FIREFLIES_NOTETAKER_EMAIL)
    try:
        access_token = token_for(db, account)
        event = create_calendar_event(
            access_token=access_token, attendee_emails=attendees, with_meet=with_meet and not meeting.get("virtual_link"), **_details(meeting)
        )
    except GoogleIntegrationError as exc:
        return f"The meeting is saved, but it wasn't added to Google Calendar. {exc}"
    meeting["google_attendees"] = attendees
    _keep_event(db, meeting, event, account, access_token)
    return None


def update_on_google(db: MongoStore, meeting, user_id: int, *, with_meet: bool) -> str | None:
    """Bring the calendar event in line with the meeting. Google tells the people invited."""
    account = account_for(db, meeting, user_id)
    if not account:
        return "Saved here, but not on Google Calendar: the Google account this meeting was set up with is no longer connected."
    attendees = _emails(db, meeting, account.get("connected_email") or "")
    try:
        access_token = token_for(db, account)
        event = update_calendar_event(
            access_token=access_token, event_id=meeting.google_event_id, attendee_emails=attendees,
            previous_emails=meeting.get("google_attendees") or [], with_meet=with_meet, **_details(meeting),
        )
    except GoogleIntegrationError as exc:
        return f"Saved here, but Google Calendar wasn't updated. {exc}"
    notetaker = [FIREFLIES_NOTETAKER_EMAIL] if FIREFLIES_NOTETAKER_EMAIL in (meeting.get("google_attendees") or []) else []
    meeting["google_attendees"] = attendees + notetaker
    _keep_event(db, meeting, event, account, access_token)
    return None


def cancel_on_google(db: MongoStore, meeting, user_id: int) -> str | None:
    account = account_for(db, meeting, user_id)
    if not account:
        return "Cancelled here, but it's still on Google Calendar: the account it was set up with is no longer connected. Delete it there too."
    try:
        delete_calendar_event(access_token=token_for(db, account), event_id=meeting.google_event_id)
    except GoogleIntegrationError as exc:
        return f"Cancelled here, but it's still on Google Calendar. {exc}"
    meeting["google_event_id"] = meeting["google_event_link"] = None
    return None


# ---- Emails for meetings that aren't on Google Calendar ------------------------------------------


def tell_by_email(db: MongoStore, meeting, user_id: int, kind: str, *, only: set[int] | None = None) -> str | None:
    """Email invited members ("invite", "update" or "cancel"). Returns a sentence to show if it can't."""
    from .outbox import has_inbox, why_not  # outbox uses the Google accounts above

    sender = db.find_by_id("users", user_id)
    people = [user.id for user in invited_users(db, meeting) if user.id != user_id and has_inbox(user) and (only is None or user.id in only)]
    if not people:
        return None
    reason = why_not(db, meeting.workspace_id, sender)
    if reason:
        return f"Saved, but nobody was emailed. {reason}"
    try:
        hit("meeting-email", str(meeting.workspace_id), 30, 86_400)
    except RateLimited:
        return "Saved, but nobody was emailed: this workspace has sent a lot of meeting emails today. Try again tomorrow."
    run_in_background("meeting_emails", _send_emails, meeting.id, people, kind, user_id)
    return None


def _send_emails(meeting_id: int, user_ids: list[int], kind: str, sender_user_id: int) -> None:
    from .outbox import senders_for

    db = store
    meeting = db.find_by_id("meetings", meeting_id)
    workspace = db.find_by_id("workspaces", meeting.workspace_id)
    calendar = calendar_file(meeting, cancelled=kind == "cancel")
    senders = senders_for(db, meeting.workspace_id, db.find_by_id("users", sender_user_id))
    for user in db.find_by_ids("users", user_ids).values():
        mail.send_meeting_email(
            to_email=user.email, full_name=user.full_name, workspace_name=workspace.name, workspace_slug=workspace.slug,
            meeting=meeting, when=when_text(meeting), kind=kind, calendar=calendar, senders=senders,
        )


def when_text(meeting) -> str:
    start = _start(meeting)
    hour = start.strftime("%I:%M %p").lstrip("0").lower()
    return f"{start.strftime('%A')} {start.day} {start.strftime('%B %Y')}, {hour}"


def _ics(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Calendar files allow 75 bytes a line; longer ones continue after a space."""
    parts, current = [], ""
    for char in line:
        if len((current + char).encode()) > 73:
            parts.append(current)
            current = ""
        current += char
    return "\r\n ".join([*parts, current])


def calendar_file(meeting, *, cancelled: bool = False) -> str:
    details = _details(meeting)
    start = details["start"].replace(tzinfo=ZoneInfo(details["time_zone"])).astimezone(timezone.utc)
    end = start + timedelta(minutes=details["duration_minutes"])
    stamp = "%Y%m%dT%H%M%SZ"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Quorum//Meetings//EN", f"METHOD:{'CANCEL' if cancelled else 'PUBLISH'}", "BEGIN:VEVENT",
        f"UID:quorum-meeting-{meeting.id}", f"SEQUENCE:{meeting.get('invite_version') or 0}", f"DTSTAMP:{datetime.utcnow().strftime(stamp)}",
        f"DTSTART:{start.strftime(stamp)}", f"DTEND:{end.strftime(stamp)}", f"SUMMARY:{_ics(meeting.title)}",
        f"LOCATION:{_ics(details['location'])}", f"DESCRIPTION:{_ics(details['description'])}",
        f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}", "END:VEVENT", "END:VCALENDAR", "",
    ]
    return "\r\n".join(_fold(line) for line in lines)
