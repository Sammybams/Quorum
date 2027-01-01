"""The Quorum team page: who can check associations, and who can change that."""

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import models, schemas, team, two_step
from ..database import MongoStore, get_db
from ..rate_limit import enforce
from ..rbac import get_current_user

router = APIRouter(prefix="/team", tags=["team"])


@router.get("/me", response_model=schemas.TeamMeOut)
def my_role(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)):
    return schemas.TeamMeOut(role=team.role_of(db, user), two_step_on=two_step.find(db, user.id) is not None)


def _list(db: MongoStore) -> list[schemas.TeamMemberOut]:
    people = team.members(db)
    added_by = db.find_by_ids("users", (record.get("added_by_user_id") for record, _person in people))
    return [
        schemas.TeamMemberOut(
            user_id=person.id, full_name=person.full_name, email=person.email, role=record.role,
            ready=bool(person.get("email_verified")) and two_step.find(db, person.id) is not None,
            added_by=added_by[record.added_by_user_id].full_name if record.get("added_by_user_id") in added_by else None,
            created_at=record.created_at,
        )
        for record, person in people
    ]


@router.get("", response_model=list[schemas.TeamMemberOut])
def list_team(db: MongoStore = Depends(get_db), _creator: models.User = Depends(team.require_creator)):
    return _list(db)


@router.post("", response_model=list[schemas.TeamMemberOut])
def add_or_change(request: Request, payload: schemas.TeamAdd, db: MongoStore = Depends(get_db), creator: models.User = Depends(team.require_creator)):
    """Needs a fresh code, so a session left open can't be used to let someone in."""
    enforce(request, "team-change", limit=30, window=3600, key=str(creator.id))
    person = db.find_one("users", {"email": payload.email.lower()})
    if not person:
        raise HTTPException(status_code=404, detail="No Quorum account uses that email. Ask them to sign up first.")
    if not person.get("email_verified"):
        raise HTTPException(status_code=409, detail="They need to confirm their email first.")
    two_step.check_code(request, db, creator, payload.code)
    team.put(db, person, payload.role, creator.id)
    team.tell_creators(db, f"{creator.full_name} made {person.full_name} ({person.email}) a {payload.role} on the Quorum team.", person)
    return _list(db)


@router.post("/{user_id}/remove", response_model=list[schemas.TeamMemberOut])
def remove(request: Request, user_id: int, payload: schemas.TeamRemove, db: MongoStore = Depends(get_db), creator: models.User = Depends(team.require_creator)):
    enforce(request, "team-change", limit=30, window=3600, key=str(creator.id))
    two_step.check_code(request, db, creator, payload.code)
    person = db.find_by_id("users", user_id)
    team.remove(db, user_id)
    if person:
        team.tell_creators(db, f"{creator.full_name} removed {person.full_name} ({person.email}) from the Quorum team.", person)
    return [] if user_id == creator.id else _list(db)
