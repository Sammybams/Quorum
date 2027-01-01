"""The Quorum team: the people who check associations and give out the Verified badge.

Kept in the database, one record per person, and managed from the team page. There are two roles:
    reviewer   checks associations
    creator    the same, and also adds and removes people

Being on the list isn't enough by itself: the person also needs a confirmed email and two-step sign-in.
The first creator is added with scripts/add_creator.py, because nobody in the app can add the first one.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import Depends, HTTPException

from . import models, two_step
from .database import MongoStore, get_db
from .email import send_team_email
from .jobs import run_in_background
from .rbac import get_current_user

CREATOR, REVIEWER = "creator", "reviewer"
NOT_ON_TEAM = "Only the Quorum team can open this."


def role_of(db: MongoStore, user) -> str | None:
    """Only a confirmed email counts, in case the address on the account was never theirs."""
    if not user.get("email_verified"):
        return None
    record = db.find_one("quorum_team", {"user_id": user.id})
    return record.role if record else None


def require_reviewer(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)) -> models.User:
    if role_of(db, user) is None:
        raise HTTPException(status_code=403, detail=NOT_ON_TEAM)
    if two_step.find(db, user.id) is None:
        raise HTTPException(status_code=403, detail=two_step.TURN_ON_FIRST)
    return user


def require_creator(user: models.User = Depends(require_reviewer), db: MongoStore = Depends(get_db)) -> models.User:
    if role_of(db, user) != CREATOR:
        raise HTTPException(status_code=403, detail="Only a creator can change the team.")
    return user


def _people(db: MongoStore, filter: dict | None = None) -> list:
    records = db.find_many("quorum_team", filter or {})
    users = db.find_by_ids("users", (record.user_id for record in records))
    return [(record, users[record.user_id]) for record in records if record.user_id in users]


def members(db: MongoStore) -> list:
    """(record, user) pairs, creators first."""
    return sorted(_people(db), key=lambda pair: (pair[0].role != CREATOR, pair[1].full_name.lower()))


def tell_creators(db: MongoStore, what: str, *also) -> None:
    """Every change is emailed to all creators, so a stolen account can't quietly add someone."""
    people = {user.id: user for _record, user in _people(db, {"role": CREATOR})} | {user.id: user for user in also}
    for person in people.values():
        run_in_background("team-email", send_team_email, to_email=person.email, full_name=person.full_name, what=what)


def put(db: MongoStore, person, role: str, added_by: int | None) -> None:
    """Add someone, or change their role."""
    if two_step.is_demo_user(db, person.id):
        raise HTTPException(status_code=422, detail="The shared demo account can't be on the team.")
    current = db.find_one("quorum_team", {"user_id": person.id})
    if current and current.role == CREATOR and role != CREATOR:
        keep_a_creator(db, person.id)
    db.collection("quorum_team").update_one(
        {"user_id": person.id},
        {"$set": {"role": role}, "$setOnInsert": {"id": db.next_id("quorum_team"), "added_by_user_id": added_by, "created_at": datetime.utcnow()}},
        upsert=True,
    )


def keep_a_creator(db: MongoStore, leaving_user_id: int) -> None:
    if not db.find_one("quorum_team", {"role": CREATOR, "user_id": {"$ne": leaving_user_id}}):
        raise HTTPException(status_code=409, detail="Add another creator first. Otherwise nobody could manage the team.")


def remove(db: MongoStore, user_id: int) -> None:
    record = db.find_one("quorum_team", {"user_id": user_id})
    if not record:
        raise HTTPException(status_code=404, detail="That person isn't on the team.")
    if record.role == CREATOR:
        keep_a_creator(db, user_id)
    db.delete_one("quorum_team", {"user_id": user_id})
