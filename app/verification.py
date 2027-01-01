"""The "Verified" badge: someone at Quorum has checked that an association is who it says it is.

The badge belongs to the name and web address that were checked. Changing either one takes it away
until we check again, so nobody can get verified as one association and then pose as another.
"""

from __future__ import annotations

import os
from datetime import datetime

from fastapi import Depends, HTTPException

from . import models, two_step
from .database import MongoStore, get_db
from .rbac import get_current_user

PENDING, VERIFIED, DECLINED = "pending", "verified", "declined"


def _same(workspace, record: dict) -> bool:
    return record.get("name") == workspace.get("name") and record.get("slug") == workspace.get("slug")


def is_verified(workspace) -> bool:
    record = (workspace or {}).get("verification") or {}
    return record.get("status") == VERIFIED and _same(workspace, record)


def state(workspace) -> str:
    """none, pending, verified, declined, or changed (it was verified under another name or address)."""
    record = workspace.get("verification") or {}
    status = record.get("status")
    if not status:
        return "none"
    if status == VERIFIED and not _same(workspace, record):
        return "changed"
    return status


def team_emails() -> set[str]:
    return {item.strip().lower() for item in os.getenv("QUORUM_TEAM_EMAILS", "").split(",") if item.strip()}


def on_team(user) -> bool:
    """Only a confirmed email counts: anyone could sign up with an address that isn't theirs."""
    return bool(user.get("email_verified")) and (user.get("email") or "").lower() in team_emails()


def require_team(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)) -> models.User:
    if not on_team(user):
        raise HTTPException(status_code=403, detail="Only the Quorum team can open this.")
    if two_step.find(db, user.id) is None:
        raise HTTPException(status_code=403, detail="Turn on two-step sign-in before you review associations.")
    return user


def ask(db: MongoStore, workspace, user, *, school: str, proof: str, link: str | None) -> None:
    db.update_one("workspaces", {"id": workspace.id}, {"verification": {
        "status": PENDING, "school": school, "proof": proof, "link": link,
        "name": workspace.name, "slug": workspace.slug,
        "requested_by_user_id": user.id, "requested_at": datetime.utcnow(),
    }})


def decide(db: MongoStore, workspace, reviewer, *, approve: bool, reason: str | None) -> None:
    db.update_one("workspaces", {"id": workspace.id}, {"verification": {
        **(workspace.get("verification") or {}),
        "status": VERIFIED if approve else DECLINED, "reason": None if approve else reason,
        "name": workspace.name, "slug": workspace.slug,
        "reviewed_by_user_id": reviewer.id, "reviewed_at": datetime.utcnow(),
    }})
