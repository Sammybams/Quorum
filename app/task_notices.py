"""Telling people about work they've been given, in Quorum and by email from whoever gave it."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime

from . import email as mail
from .database import MongoStore, store
from .jobs import run_in_background
from .outbox import has_inbox, notify, senders_for, why_not
from .rate_limit import RateLimited, hit

logger = logging.getLogger(__name__)


def _due(value: str | None) -> str:
    try:
        day = datetime.strptime((value or "")[:10], "%Y-%m-%d")
    except ValueError:
        return ""
    return f" (due {day.strftime('%a')} {day.day} {day.strftime('%b')})"


def tell_assignees(db: MongoStore, workspace_id: int, giver_user_id: int, tasks: list, *, meeting_title: str | None = None) -> None:
    """One notice per person, however many tasks they got. Nobody is told about work they gave themselves."""
    members = db.find_by_ids("workspace_members", (task.get("assigned_to_member_id") for task in tasks))
    per_person = defaultdict(list)
    for task in tasks:
        member = members.get(task.get("assigned_to_member_id"))
        if member and member.get("status") == "active" and member.user_id != giver_user_id:
            per_person[member.user_id].append(f"{task.title}{_due(task.get('due_date'))}")
    if not per_person:
        return
    workspace = db.find_by_id("workspaces", workspace_id)
    giver = db.find_by_id("users", giver_user_id)
    name = giver.full_name if giver else workspace.name
    source = f" from {meeting_title}" if meeting_title else ""
    for user_id, lines in per_person.items():
        what = "a task" if len(lines) == 1 else f"{len(lines)} tasks"
        notify(db, workspace_id, user_id, title=f"{name} gave you {what}{source}", body="\n".join(lines), link=f"/{workspace.slug}/tasks")
    if why_not(db, workspace_id, giver):
        return
    try:
        hit("task-email", str(workspace_id), 100, 86_400)
    except RateLimited:
        return  # they still see it in Quorum
    run_in_background("task_emails", _send_emails, workspace_id, giver_user_id, dict(per_person), source)


def _send_emails(workspace_id: int, giver_user_id: int, per_person: dict[int, list[str]], source: str) -> None:
    db = store
    workspace = db.find_by_id("workspaces", workspace_id)
    giver = db.find_by_id("users", giver_user_id)
    senders = senders_for(db, workspace_id, giver)
    for user_id, user in db.find_by_ids("users", per_person).items():
        if has_inbox(user):
            mail.send_task_email(
                to_email=user.email, full_name=user.full_name, giver=giver.full_name, workspace_name=workspace.name,
                workspace_slug=workspace.slug, tasks=per_person[user_id], source=source, senders=senders,
            )
