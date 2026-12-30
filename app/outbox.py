"""Whose email address Quorum's messages come from.

What people do on Quorum goes out as them: from their own Gmail if they connected it, else from the workspace's shared
Gmail, else from Quorum's own address. Password resets and sign-in alerts never use this: they always come from Quorum.
"""

from __future__ import annotations

from datetime import datetime

from .database import MongoStore
from .email import Sender, email_configured
from .meeting_invites import google_accounts, token_for
from .services.google import GoogleIntegrationError, gmail_send_available, send_gmail_message


def gmail_accounts(db: MongoStore, workspace_id: int, user_id: int) -> list:
    """The Gmail accounts this person's messages can go out from, best first: their own, then the shared one."""
    return [account for account in google_accounts(db, workspace_id, user_id).values() if gmail_send_available(account)]


def senders_for(db: MongoStore, workspace_id: int, user) -> list[Sender]:
    """Ways to send this person's messages, in the order to try them."""
    senders = []
    for account in gmail_accounts(db, workspace_id, user.id) if user else []:
        if not account.get("connected_email"):
            continue
        try:
            access_token = token_for(db, account)
        except GoogleIntegrationError:
            continue  # expired or taken away in Google: use the next way
        senders.append(
            Sender(
                address=account.connected_email,
                name=user.full_name,
                reply_to=None if account.provider.startswith("google_user:") else user.email,
                send=lambda message, token=access_token: send_gmail_message(access_token=token, message=message),
            )
        )
    return senders


def why_not(db: MongoStore, workspace_id: int, user) -> str | None:
    """Why this person's messages can't be emailed, or None when they can."""
    if user and gmail_accounts(db, workspace_id, user.id):
        return None
    if not email_configured():
        return "Connect your Google account so emails can go out from you."
    if not user or not user.get("email_verified"):  # these go out in Quorum's name
        return "Verify your own email first: check your inbox for the link."
    return None


def sends_from(db: MongoStore, workspace_id: int, user) -> str | None:
    """The address people will see, if it's a Gmail."""
    accounts = gmail_accounts(db, workspace_id, user.id) if user else []
    return accounts[0].get("connected_email") if accounts else None


def has_inbox(user) -> bool:
    return bool(user.get("email")) and not user.email.endswith(".local")  # the demo's made-up people


def notify(db: MongoStore, workspace_id: int, user_id: int, *, title: str, body: str, link: str) -> None:
    """Something for the bell at the top of the page."""
    db.insert("notifications", {
        "workspace_id": workspace_id, "user_id": user_id, "title": title, "body": body, "link": link, "channels": ["in_app"],
        "read_at": None, "delivered_at": datetime.utcnow(),
    })
