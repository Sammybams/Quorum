"""An association can't invite people or collect money until its owner has confirmed their email."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .email import email_configured


def _unconfirmed_owner(db: Any, workspace_id: int):
    # Not enforced when this server can't send email, since nobody could confirm.
    if not email_configured():
        return None
    workspace = db.find_by_id("workspaces", workspace_id)
    owner = db.find_by_id("users", workspace.get("owner_user_id")) if workspace else None
    return owner if owner and not owner.get("email_verified") else None


def owner_email_unverified(db: Any, workspace_id: int) -> bool:
    return _unconfirmed_owner(db, workspace_id) is not None


def require_confirmed_owner(db: Any, workspace_id: int, user_id: int) -> None:
    owner = _unconfirmed_owner(db, workspace_id)
    if owner is None:
        return
    if owner.id == user_id:
        raise HTTPException(status_code=403, detail=f"Confirm your email first. Open the link we sent to {owner.email}.")
    raise HTTPException(status_code=403, detail="The workspace owner needs to confirm their email before anyone can do this.")
