from __future__ import annotations

import logging
import base64
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from urllib.parse import quote, urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from ..email import EmailResult, build_invitation_email
from ..utils.secret_box import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)


load_dotenv()


GOOGLE_GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_CALENDAR_EVENTS_SCOPE = "https://www.googleapis.com/auth/calendar.events"

# Keep this list to what the code actually calls: every sensitive scope must be justified in Google's
# OAuth verification, and restricted scopes (e.g. drive.readonly) would also need a paid security
# assessment. Meet transcripts are read through the Docs API, so documents.readonly is enough.
GOOGLE_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/documents.readonly",
    "https://www.googleapis.com/auth/meetings.space.created",
    "https://www.googleapis.com/auth/meetings.space.readonly",
    GOOGLE_GMAIL_SEND_SCOPE,
    GOOGLE_CALENDAR_EVENTS_SCOPE,
]


# Someone connecting their own account to schedule meetings isn't asked to let Quorum send email as them.
OWN_ACCOUNT_SCOPES = [scope for scope in GOOGLE_SCOPES if scope != GOOGLE_GMAIL_SEND_SCOPE]


class GoogleIntegrationError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class GoogleTokenBundle:
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    scope: str
    id_token: str | None = None


@dataclass
class GoogleUserProfile:
    email: str | None
    name: str | None


@dataclass
class GoogleMeetSpace:
    name: str
    meeting_uri: str


def google_scope_set(scope_value: str | None) -> set[str]:
    return {scope.strip() for scope in (scope_value or "").split() if scope.strip()}


def google_configured() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def google_redirect_uri() -> str:
    explicit = os.getenv("GOOGLE_OAUTH_REDIRECT_URI")
    if explicit:
        return explicit
    backend_base = os.getenv("BACKEND_PUBLIC_URL") or "http://localhost:8000"
    api_prefix = (os.getenv("API_PREFIX") or "/api/v1").rstrip("/")
    return f"{backend_base.rstrip('/')}{api_prefix}/integrations/google/callback"


def build_google_authorization_url(*, state: str, scopes: list[str] = GOOGLE_SCOPES) -> str:
    if not google_configured():
        raise GoogleIntegrationError("Google OAuth is not configured.")
    query = urlencode(
        {
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "redirect_uri": google_redirect_uri(),
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"https://accounts.google.com/o/oauth2/v2/auth?{query}"


def exchange_google_code(*, code: str) -> GoogleTokenBundle:
    if not google_configured():
        raise GoogleIntegrationError("Google OAuth is not configured.")
    payload = urlencode(
        {
            "code": code,
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
            "redirect_uri": google_redirect_uri(),
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    data = _google_request("https://oauth2.googleapis.com/token", method="POST", data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    return _token_bundle(data)


def refresh_google_token(*, refresh_token: str) -> GoogleTokenBundle:
    payload = urlencode(
        {
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    data = _google_request("https://oauth2.googleapis.com/token", method="POST", data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    return _token_bundle(data)


def get_google_profile(*, access_token: str) -> GoogleUserProfile:
    data = _google_request(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    return GoogleUserProfile(email=data.get("email"), name=data.get("name"))


def create_google_meet_space(*, access_token: str) -> GoogleMeetSpace:
    data = _google_request(
        "https://meet.googleapis.com/v2/spaces",
        method="POST",
        data=json.dumps({}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )
    return GoogleMeetSpace(name=data["name"], meeting_uri=data["meetingUri"])


def latest_conference_record_for_space(*, access_token: str, space_name: str) -> dict | None:
    filter_query = urlencode({"pageSize": 10, "filter": f'space.name = "{space_name}"'})
    data = _google_request(
        f"https://meet.googleapis.com/v2/conferenceRecords?{filter_query}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    records = data.get("conferenceRecords") or []
    return records[0] if records else None


def latest_transcript_for_conference(*, access_token: str, conference_record_name: str) -> dict | None:
    data = _google_request(
        f"https://meet.googleapis.com/v2/{conference_record_name}/transcripts?pageSize=10",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    transcripts = data.get("transcripts") or []
    file_ready = [item for item in transcripts if item.get("state") == "FILE_GENERATED"]
    return (file_ready or transcripts or [None])[0]


def google_doc_text(*, access_token: str, document_id: str) -> str:
    document = _google_request(
        f"https://docs.googleapis.com/v1/documents/{document_id}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    body = document.get("body", {}).get("content", [])
    parts: list[str] = []
    for item in body:
        paragraph = item.get("paragraph")
        if not paragraph:
            continue
        text_run = []
        for element in paragraph.get("elements", []):
            content = element.get("textRun", {}).get("content")
            if content:
                text_run.append(content)
        block = "".join(text_run).strip()
        if block:
            parts.append(block)
    return "\n".join(parts).strip()


def store_google_tokens(integration, access_token: str | None, refresh_token: str | None) -> None:
    """Put tokens on the record encrypted. Google only sends a refresh token on first consent, so
    a missing one keeps what is already stored."""
    if access_token:
        integration["access_token_encrypted"] = encrypt_secret(access_token)
    if refresh_token:
        integration["refresh_token_encrypted"] = encrypt_secret(refresh_token)
    integration["access_token"] = None
    integration["refresh_token"] = None


def read_google_tokens(integration) -> tuple[str | None, str | None]:
    """(access, refresh). Falls back to the plain fields used before tokens were encrypted."""
    return (
        decrypt_secret(integration.get("access_token_encrypted")) or integration.get("access_token"),
        decrypt_secret(integration.get("refresh_token_encrypted")) or integration.get("refresh_token"),
    )


def encrypt_stored_google_tokens(db) -> int:
    """Encrypt tokens saved in plain text by earlier versions. Safe to run on every start."""
    changed = 0
    for integration in db.find_many("integrations", {"provider": "google_workspace"}):
        if integration.get("access_token") or integration.get("refresh_token"):
            store_google_tokens(integration, integration.get("access_token"), integration.get("refresh_token"))
            db.save("integrations", integration)
            changed += 1
    return changed


def access_token_for_integration(integration) -> tuple[str, datetime | None]:
    access_token, refresh_token = read_google_tokens(integration)
    expires_at = integration.get("expires_at")
    now = datetime.utcnow() + timedelta(seconds=60)
    if access_token and (expires_at is None or expires_at > now):
        return access_token, expires_at
    if not refresh_token:
        raise GoogleIntegrationError("The Google connection has expired. Disconnect and reconnect it in Settings.")
    refreshed = refresh_google_token(refresh_token=refresh_token)
    store_google_tokens(integration, refreshed.access_token, refreshed.refresh_token)
    integration["expires_at"] = refreshed.expires_at
    integration["scope"] = refreshed.scope
    integration["updated_at"] = datetime.utcnow()
    return refreshed.access_token, refreshed.expires_at


@dataclass
class GoogleCalendarEvent:
    event_id: str
    html_link: str | None
    meet_link: str | None
    meeting_code: str | None


def calendar_available(integration) -> bool:
    if not integration or integration.get("status") != "connected":
        return False
    return GOOGLE_CALENDAR_EVENTS_SCOPE in google_scope_set(integration.get("scope"))


def create_calendar_event(
    *,
    access_token: str,
    title: str,
    description: str,
    start: datetime,
    duration_minutes: int,
    time_zone: str,
    attendee_emails: list[str],
    location: str = "",
    with_meet: bool = True,
) -> GoogleCalendarEvent:
    """Create an event on the connected account's primary calendar, optionally with a Meet link.

    Google emails the invite to every attendee (sendUpdates=all).
    """
    body = _event_body(title, description, start, duration_minutes, time_zone, location)
    body["attendees"] = [{"email": email} for email in attendee_emails]
    if with_meet:
        body["conferenceData"] = _new_meet_link()
    query = urlencode({"conferenceDataVersion": 1 if with_meet else 0, "sendUpdates": "all" if attendee_emails else "none"})
    data = _google_request(
        f"https://www.googleapis.com/calendar/v3/calendars/primary/events?{query}",
        method="POST",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
    )
    return _event_out(data)


def _event_body(title: str, description: str, start: datetime, duration_minutes: int, time_zone: str, location: str) -> dict:
    end = start + timedelta(minutes=duration_minutes)
    return {
        "summary": title,
        "description": description,
        "location": location,
        "start": {"dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": time_zone},
        "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": time_zone},
    }


def _new_meet_link() -> dict:
    return {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}


def _event_out(data: dict) -> GoogleCalendarEvent:
    return GoogleCalendarEvent(
        event_id=data["id"],
        html_link=data.get("htmlLink"),
        meet_link=data.get("hangoutLink"),
        meeting_code=(data.get("conferenceData") or {}).get("conferenceId"),
    )


def update_calendar_event(
    *,
    access_token: str,
    event_id: str,
    title: str,
    description: str,
    start: datetime,
    duration_minutes: int,
    time_zone: str,
    attendee_emails: list[str],
    previous_emails: list[str],
    location: str = "",
    with_meet: bool = True,
) -> GoogleCalendarEvent:
    """Change an event Quorum created. Replies people already gave are kept, and so is anyone added in Google itself."""
    url = f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{quote(event_id, safe='')}"
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    current = _google_request(url, headers=headers)
    wanted, previous = set(attendee_emails), set(previous_emails)
    kept = [
        person for person in current.get("attendees") or []
        if (address := (person.get("email") or "").lower()) in wanted or address not in previous or address.endswith("@fireflies.ai")
    ]
    already = {(person.get("email") or "").lower() for person in kept}
    body = _event_body(title, description, start, duration_minutes, time_zone, location)
    body["attendees"] = kept + [{"email": email} for email in attendee_emails if email not in already]
    if with_meet and not current.get("conferenceData"):
        body["conferenceData"] = _new_meet_link()
    elif not with_meet and current.get("conferenceData"):
        body["conferenceData"] = None
    everyone = bool(body["attendees"] or current.get("attendees"))
    query = urlencode({"conferenceDataVersion": 1, "sendUpdates": "all" if everyone else "none"})
    return _event_out(_google_request(f"{url}?{query}", method="PATCH", data=json.dumps(body).encode("utf-8"), headers=headers))


def delete_calendar_event(*, access_token: str, event_id: str) -> None:
    """Take an event off the calendar; Google tells everyone invited. Already gone counts as done."""
    try:
        _google_request(
            f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{quote(event_id, safe='')}?sendUpdates=all",
            method="DELETE",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except GoogleIntegrationError as exc:
        if exc.status not in {404, 410}:
            raise


def meet_space_name_for_code(*, access_token: str, meeting_code: str) -> str | None:
    """Resolve a Meet code (abc-defg-hij) to its space resource name so transcripts can be synced later."""
    try:
        data = _google_request(
            f"https://meet.googleapis.com/v2/spaces/{meeting_code}",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except GoogleIntegrationError as exc:
        logger.warning("Couldn't resolve the Google Meet space for a meeting code: %s", exc)
        return None
    return data.get("name")


def gmail_send_available(integration) -> bool:
    if not integration or integration.get("status") != "connected":
        return False
    return GOOGLE_GMAIL_SEND_SCOPE in google_scope_set(integration.get("scope"))


def send_gmail_invitation(
    *,
    access_token: str,
    connected_email: str,
    sender_name: str,
    to_email: str,
    workspace_name: str,
    role_name: str,
    token: str,
    note: str | None = None,
    reply_to: str | None = None,
) -> EmailResult:
    if not connected_email:
        return EmailResult(status="failed", error="Connected Google account email was not available.", provider="google")

    message = build_invitation_email(
        to_email=to_email,
        workspace_name=workspace_name,
        role_name=role_name,
        token=token,
        note=note,
        reply_to=reply_to,
        from_email=connected_email,
        from_name=sender_name,
    )

    try:
        send_gmail_message(access_token=access_token, message=message)
    except GoogleIntegrationError as exc:
        return EmailResult(status="failed", error=str(exc)[:500], provider="google", sender=connected_email)

    return EmailResult(status="sent", provider="google", sender=connected_email)


def send_gmail_message(*, access_token: str, message: EmailMessage) -> dict:
    raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8").rstrip("=")
    return _google_request(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        method="POST",
        data=json.dumps({"raw": raw_message}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )


def _google_request(url: str, *, method: str = "GET", data: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    request = Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise GoogleIntegrationError(_friendly_google_error(exc.code, detail), exc.code) from exc
    except (URLError, TimeoutError) as exc:
        raise GoogleIntegrationError("Could not reach Google. Try again in a moment.") from exc
    return json.loads(raw) if raw.strip() else {}


def _friendly_google_error(status: int, detail: str) -> str:
    """Turn Google's JSON error bodies into one readable sentence."""
    if status == 401:
        return "Google access has expired or was revoked. Reconnect Google in Integrations."
    message = ""
    try:
        payload = json.loads(detail)
        error = payload.get("error")
        message = error.get("message", "") if isinstance(error, dict) else str(payload.get("error_description") or error or "")
    except (ValueError, AttributeError):
        message = detail
    if status == 403:
        return f"Google refused the request: {message or 'permission denied'}. Reconnect Google to grant access."
    return (message or f"Google returned an error ({status}).")[:240]


def _token_bundle(payload: dict) -> GoogleTokenBundle:
    expires_in = payload.get("expires_in")
    expires_at = datetime.utcnow() + timedelta(seconds=int(expires_in)) if expires_in else None
    return GoogleTokenBundle(
        access_token=payload["access_token"],
        refresh_token=payload.get("refresh_token"),
        expires_at=expires_at,
        scope=payload.get("scope", ""),
        id_token=payload.get("id_token"),
    )
