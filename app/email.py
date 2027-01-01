import base64
import html
import json
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Callable, Sequence
from urllib.error import HTTPError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailResult:
    status: str
    error: str | None = None
    provider: str | None = None
    sender: str | None = None


@dataclass
class Sender:
    """Someone's connected Gmail (see outbox.py)."""

    address: str
    name: str
    send: Callable[[EmailMessage], object]
    reply_to: str | None = None
    stopped: bool = False  # refused by Google, so not worth trying for the rest of a batch


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def _from_address() -> str:
    return os.getenv("EMAIL_FROM") or os.getenv("SMTP_FROM_EMAIL") or ""


def _service() -> str:
    """What sends Quorum's own emails. Brevo goes over the web, which works where a host blocks mail ports (Render's free plan)."""
    return "brevo" if os.getenv("BREVO_API_KEY") else "smtp"


def email_configured() -> bool:
    return bool((os.getenv("BREVO_API_KEY") or os.getenv("SMTP_HOST")) and _from_address())


def _frontend_url() -> str:
    return (
        os.getenv("FRONTEND_URL")
        or os.getenv("PUBLIC_APP_URL")
        or os.getenv("APP_URL")
        or "http://localhost:3000"
    ).rstrip("/")


def _one_line(value: str) -> str:
    """Names and titles go into email headers, where a line break would start a new header."""
    return " ".join(str(value).split())


def invitation_url(token: str) -> str:
    return f"{_frontend_url()}/invites/{token}"


def verification_url(token: str) -> str:
    return f"{_frontend_url()}/verify-email?token={token}"


def reset_password_url(token: str) -> str:
    return f"{_frontend_url()}/reset-password/{token}"


def send_invitation_email(
    *,
    to_email: str,
    workspace_name: str,
    role_name: str,
    token: str,
    note: str | None = None,
    reply_to: str | None = None,
    senders: Sequence[Sender] = (),
) -> EmailResult:
    def build(from_email: str, from_name: str) -> EmailMessage:
        return build_invitation_email(
            to_email=to_email, workspace_name=workspace_name, role_name=role_name, token=token, note=note,
            reply_to=reply_to, from_email=from_email, from_name=from_name,
        )

    return _send(build, senders)


def _send(build: Callable[[str, str], EmailMessage], senders: Sequence[Sender] = ()) -> EmailResult:
    """Try each Gmail in turn, then Quorum's own address."""
    refused = None
    for sender in senders:
        if sender.stopped:
            continue
        message = build(sender.address, sender.name)
        if sender.reply_to and "Reply-To" not in message:
            message["Reply-To"] = sender.reply_to
        try:
            sender.send(message)
            return EmailResult(status="sent", provider="google", sender=sender.address)
        except Exception as exc:
            logger.warning("Sending email failed (google): %s", exc)
            refused = str(exc)[:500]
            sender.stopped = getattr(exc, "status", None) in {401, 403, 429}

    service = _service()
    if not email_configured():
        return EmailResult(status="failed" if refused else "not_configured", error=refused, provider="google" if refused else service)
    from_email = _from_address()
    try:
        _deliver(build(from_email, os.getenv("EMAIL_FROM_NAME") or os.getenv("SMTP_FROM_NAME") or "Quorum"))
    except Exception as exc:  # Email services raise several different exception types.
        logger.error("Sending email failed (%s): %s", service, exc, exc_info=True)
        return EmailResult(status="failed", error=str(exc), provider=service, sender=from_email)
    return EmailResult(status="sent", error=refused, provider=f"{service}_fallback" if refused else service, sender=from_email)


def build_invitation_email(
    *,
    to_email: str,
    workspace_name: str,
    role_name: str,
    token: str,
    note: str | None = None,
    reply_to: str | None = None,
    from_email: str,
    from_name: str,
) -> EmailMessage:
    link = invitation_url(token)
    subject = _one_line(f"Join {workspace_name} on Quorum")

    safe_workspace = html.escape(workspace_name)
    safe_role = html.escape(role_name)
    safe_note = html.escape(note or "")
    safe_link = html.escape(link)

    message = EmailMessage()
    message["Subject"] = _one_line(subject)
    message["From"] = formataddr((_one_line(from_name), from_email))
    message["To"] = to_email
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(
        "\n".join(
            [
                f"You have been invited to join {workspace_name} as {role_name}.",
                "",
                note or "",
                "",
                f"Accept the invitation: {link}",
            ]
        )
    )
    message.add_alternative(
        f"""
        <!doctype html>
        <html>
          <body style="margin:0;background:#f8fafc;font-family:Inter,Arial,sans-serif;color:#0f172a;">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 16px;">
              <tr>
                <td align="center">
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;padding:28px;">
                    <tr>
                      <td>
                        <p style="margin:0 0 12px;color:#64748b;font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;">Quorum invite</p>
                        <h1 style="margin:0 0 12px;font-size:24px;line-height:1.2;color:#0f172a;">Join {safe_workspace}</h1>
                        <p style="margin:0 0 18px;font-size:15px;line-height:1.6;color:#475569;">You have been invited to join <strong>{safe_workspace}</strong> as <strong>{safe_role}</strong>.</p>
                        {f'<p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#475569;">{safe_note}</p>' if safe_note else ''}
                        <p style="margin:0 0 24px;font-size:14px;line-height:1.6;color:#64748b;">This invite expires in 72 hours.</p>
                        <a href="{safe_link}" style="display:inline-block;background:#1b5ef7;color:#ffffff;text-decoration:none;border-radius:8px;padding:12px 18px;font-weight:600;font-size:14px;">Accept invitation</a>
                        <p style="margin:24px 0 0;font-size:12px;line-height:1.5;color:#94a3b8;">If the button does not work, paste this link into your browser:<br>{safe_link}</p>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
          </body>
        </html>
        """,
        subtype="html",
    )
    return message


def send_verification_email(*, to_email: str, full_name: str, token: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    link = verification_url(token)
    subject = "Confirm your Quorum email"
    return _send_simple_email(
        to_email=to_email,
        subject=subject,
        intro=f"Hi {full_name}, confirm your email so you can invite people and collect money on Quorum.",
        action_label="Confirm my email",
        action_url=link,
        footer="This link expires in 24 hours.",
    )


def send_password_reset_email(*, to_email: str, full_name: str, token: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    link = reset_password_url(token)
    subject = "Reset your Quorum password"
    return _send_simple_email(
        to_email=to_email,
        subject=subject,
        intro=f"Hi {full_name}, use the button below to reset your password.",
        action_label="Reset password",
        action_url=link,
        footer="This link expires in 1 hour. If you did not request this, you can ignore this email.",
    )


MEETING_EMAILS = {
    "invite": ("Invitation", "You're invited to"),
    "update": ("Updated", "The details changed for"),
    "cancel": ("Cancelled", "This meeting is cancelled:"),
}


def send_meeting_email(
    *, to_email: str, full_name: str, workspace_name: str, workspace_slug: str, meeting, when: str, kind: str, calendar: str,
    senders: Sequence[Sender] = (),
) -> EmailResult:
    label, opening = MEETING_EMAILS[kind]
    where = meeting.get("venue") or ("Online" if meeting.get("virtual_link") else "")
    link = f"Join online: {meeting.virtual_link}" if meeting.get("virtual_link") and kind != "cancel" else ""
    return _send_simple_email(
        to_email=to_email,
        subject=f"{label}: {meeting.title} ({when})",
        intro=f"Hi {full_name}, {opening[0].lower()}{opening[1:]} {meeting.title}, {when}{f', {where}' if where else ''}.",
        action_label="Open the meeting",
        action_url=f"{_frontend_url()}/{workspace_slug}/meetings/{meeting.id}",
        footer=" ".join(filter(None, [link, f"Sent by {workspace_name} on Quorum."])),
        calendar=calendar,
        senders=senders,
    )


def send_task_email(
    *, to_email: str, full_name: str, giver: str, workspace_name: str, workspace_slug: str, tasks: list[str], source: str,
    senders: Sequence[Sender] = (),
) -> EmailResult:
    what = "a task" if len(tasks) == 1 else f"{len(tasks)} tasks"
    return _send_simple_email(
        to_email=to_email,
        subject=f"{giver} gave you {what}{source}",
        intro=f"Hi {full_name}, {giver} gave you {what}{source}:",
        points=tasks,
        action_label="See your tasks",
        action_url=f"{_frontend_url()}/{workspace_slug}/tasks",
        footer=f"Sent by {workspace_name} on Quorum.",
        senders=senders,
    )


def _send_simple_email(
    *,
    to_email: str,
    subject: str,
    intro: str,
    action_label: str,
    action_url: str,
    footer: str,
    calendar: str | None = None,
    points: Sequence[str] = (),
    senders: Sequence[Sender] = (),
) -> EmailResult:
    def build(from_email: str, from_name: str) -> EmailMessage:
        return _simple_message(from_email, from_name, to_email, subject, intro, points, action_label, action_url, footer, calendar)

    return _send(build, senders)


def _simple_message(
    from_email: str, from_name: str, to_email: str, subject: str, intro: str, points: Sequence[str],
    action_label: str, action_url: str, footer: str, calendar: str | None,
) -> EmailMessage:
    list_html = "".join(f"<li>{html.escape(point)}</li>" for point in points)
    message = EmailMessage()
    message["Subject"] = _one_line(subject)
    message["From"] = formataddr((_one_line(from_name), from_email))
    message["To"] = to_email
    message.set_content("\n".join([intro, "", *(f"- {_one_line(point)}" for point in points), *([""] if points else []), action_url, "", footer]))
    message.add_alternative(
        f"""
        <!doctype html>
        <html>
          <body style="margin:0;background:#f8fafc;font-family:Inter,Arial,sans-serif;color:#0f172a;">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 16px;">
              <tr>
                <td align="center">
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#ffffff;border:1px solid #e5e7eb;border-radius:10px;padding:28px;">
                    <tr>
                      <td>
                        <p style="margin:0 0 18px;font-size:15px;line-height:1.6;color:#475569;">{html.escape(intro)}</p>
                        {f'<ul style="margin:0 0 18px;padding-left:20px;font-size:15px;line-height:1.6;color:#0f172a;">{list_html}</ul>' if list_html else ""}
                        <a href="{html.escape(action_url)}" style="display:inline-block;background:#1b5ef7;color:#ffffff;text-decoration:none;border-radius:8px;padding:12px 18px;font-weight:600;font-size:14px;">{html.escape(action_label)}</a>
                        <p style="margin:24px 0 0;font-size:12px;line-height:1.5;color:#94a3b8;">{html.escape(footer)}<br>{html.escape(action_url)}</p>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
          </body>
        </html>
        """,
        subtype="html",
    )

    if calendar:
        message.add_attachment(calendar, subtype="calendar", filename="meeting.ics")
    return message


def send_announcement_email(
    *,
    to_email: str,
    full_name: str,
    workspace_name: str,
    title: str,
    body: str,
    senders: Sequence[Sender] = (),
) -> EmailResult:
    return _send_simple_email(
        to_email=to_email,
        subject=f"{workspace_name}: {title}",
        intro=f"Hi {full_name}, {workspace_name} shared an announcement: {title}",
        action_label="Open Quorum",
        action_url=_frontend_url(),
        footer=body[:400],
        senders=senders,
    )


def send_payout_change_email(*, to_email: str, workspace_name: str, workspace_slug: str, what: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    return _send_simple_email(
        to_email=to_email,
        subject=f"{workspace_name}: online payments changed",
        intro=what,
        action_label="Check the bank account",
        action_url=f"{_frontend_url()}/{workspace_slug}/settings/payouts",
        footer="If you didn't expect this, turn off online payments on that page and speak to your officers.",
    )


def send_two_step_email(*, to_email: str, full_name: str, what: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    return _send_simple_email(
        to_email=to_email,
        subject="Your Quorum sign-in changed",
        intro=f"Hi {full_name}, {what[0].lower()}{what[1:]}",
        action_label="Change your password",
        action_url=f"{_frontend_url()}/forgot-password",
        footer="If this was you, there's nothing to do. If it wasn't, change your password now and tell your officers.",
    )


def send_team_email(*, to_email: str, full_name: str, what: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    return _send_simple_email(
        to_email=to_email,
        subject="The Quorum team changed",
        intro=f"Hi {full_name}, {what}",
        action_label="Open the team page",
        action_url=f"{_frontend_url()}/admin/team",
        footer="If you didn't expect this, check the team page now and change your password.",
    )


def _brevo_body(message: EmailMessage) -> dict:
    """The same message in Brevo's format."""

    def person(header: str) -> dict:
        name, address = parseaddr(str(message[header]))
        return {"email": address, **({"name": name[:70]} if name else {})}

    def text(value: str) -> str:
        # Brevo fills in {{ }} and {% %} itself. People can type those in names and notes, so they're split up here.
        return value.replace("{{", "{ {").replace("{%", "{ %")

    plain, rich = message.get_body(("plain",)), message.get_body(("html",))
    body = {
        "sender": person("From"),
        "to": [person("To")],
        # Always set: Brevo may show its own address as the sender, and replies to that would be lost.
        "replyTo": person("Reply-To" if message["Reply-To"] else "From"),
        "subject": text(str(message["Subject"])),
        "textContent": text(plain.get_content()) if plain else "",
        "htmlContent": text(rich.get_content()) if rich else "",
    }
    files = [
        {"name": part.get_filename(), "content": base64.b64encode(part.get_payload(decode=True)).decode()}
        for part in message.iter_attachments()
    ]
    return {**body, **({"attachment": files} if files else {})}


def _deliver_with_brevo(message: EmailMessage) -> None:
    request = Request(
        BREVO_URL,
        data=json.dumps(_brevo_body(message)).encode(),
        headers={"api-key": os.environ["BREVO_API_KEY"].strip(), "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10):
            return
    except HTTPError as exc:
        # Brevo says why in the reply, for example that the sender isn't confirmed or this server's IP address isn't allowed.
        try:
            reason = json.loads(exc.read()).get("message")
        except (ValueError, AttributeError):
            reason = None
        raise RuntimeError(f"Brevo refused it ({exc.code}): {reason or 'no reason given'}") from exc


def _deliver(message: EmailMessage) -> None:
    if _service() == "brevo":
        return _deliver_with_brevo(message)
    host = os.getenv("SMTP_HOST", "")
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    use_ssl = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
    use_tls = os.getenv("SMTP_USE_TLS", "true").lower() == "true"

    if use_ssl:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=10) as server:
            if username and password:
                server.login(username, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=10) as server:
            if use_tls:
                server.starttls(context=ssl.create_default_context())
            if username and password:
                server.login(username, password)
            server.send_message(message)


def send_verification_request_email(*, to_email: str, workspace_name: str) -> EmailResult:
    """To the Quorum team."""
    if not email_configured():
        return EmailResult(status="not_configured")

    return _send_simple_email(
        to_email=to_email,
        subject=f"{workspace_name} asked to be verified",
        intro=f"{workspace_name} asked for the Verified badge.",
        action_label="Review it",
        action_url=f"{_frontend_url()}/admin/verification",
        footer="Contact the association another way before you approve it. Don't rely only on what they wrote.",
    )


def send_verification_decision_email(*, to_email: str, workspace_slug: str, title: str, body: str) -> EmailResult:
    if not email_configured():
        return EmailResult(status="not_configured")

    return _send_simple_email(
        to_email=to_email,
        subject=title,
        intro=f"{title}. {body}",
        action_label="Open your settings",
        action_url=f"{_frontend_url()}/{workspace_slug}/settings/workspace",
        footer="You're getting this because you own this workspace on Quorum.",
    )
