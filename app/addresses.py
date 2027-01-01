"""Each association's web address (its "slug"), and the ones it used before.

Links to an association get shared in group chats and printed on posters. So an address it gives up
keeps leading to it, and nobody else can take it: otherwise a stranger could collect money from
people who followed an old link.
"""

from __future__ import annotations

from fastapi import HTTPException

from .database import MongoStore
from .utils.urls import validate_public_slug

TAKEN = "That web address is already taken. Try another one."
# Every old address stays reserved, so there has to be a limit to how many one association can hold.
MOST_OLD_ADDRESSES = 5


def find_workspace(db: MongoStore, slug: str):
    """The association at this address, or the one that used to be."""
    return db.find_one("workspaces", {"slug": slug}) or db.find_one("workspaces", {"former_slugs": slug})


def require_free(db: MongoStore, slug: str, workspace_id: int | None = None) -> None:
    """Refuse an address that is, or was, another association's. Its own old ones are fine."""
    holder = find_workspace(db, slug)
    if holder and holder.id != workspace_id:
        raise HTTPException(status_code=409, detail=TAKEN)


def move(db: MongoStore, workspace, wanted: str) -> None:
    """Give the association a new address and keep the old one leading to it. Changes `workspace`; doesn't save."""
    new = validate_public_slug(wanted, kind="web")
    if new == workspace.slug:
        return
    require_free(db, new, workspace.id)
    former = [slug for slug in workspace.get("former_slugs") or [] if slug != new] + [workspace.slug]
    if len(former) > MOST_OLD_ADDRESSES:
        raise HTTPException(
            status_code=409,
            detail=f"You've already changed your web address {MOST_OLD_ADDRESSES} times, and we keep every old one working. Go back to one you've used before.",
        )
    workspace["former_slugs"] = former
    workspace["slug"] = new


def suggest(db: MongoStore, slug: str) -> str | None:
    """The nearest free address, such as "unilag-chess-2"."""
    for number in range(2, 12):
        option = f"{slug[:110]}-{number}"
        if not find_workspace(db, option):
            return option
    return None
