"""Asking for the Verified badge, and the Quorum team's side of it."""

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import models, schemas, verification
from ..database import MongoStore, get_db
from ..email import send_verification_decision_email, send_verification_request_email
from ..jobs import run_in_background
from ..outbox import has_inbox, notify
from ..owner_email import require_confirmed_owner
from ..rate_limit import enforce
from ..rbac import require_workspace_permission
from ..utils.revalidate import revalidate_path

router = APIRouter(prefix="/workspaces/{workspace_id}/verification", tags=["verification"])
team_router = APIRouter(prefix="/verification", tags=["verification"])


def _workspace(db: MongoStore, workspace_id: int):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


def _out(workspace) -> schemas.VerificationOut:
    record = workspace.get("verification") or {}
    return schemas.VerificationOut(
        status=verification.state(workspace),
        school=record.get("school") or workspace.get("university"),
        reason=record.get("reason"),
        requested_at=record.get("requested_at"),
    )


@router.get("", response_model=schemas.VerificationOut)
def get_verification(
    workspace_id: int, db: MongoStore = Depends(get_db), _membership=Depends(require_workspace_permission("settings.edit"))
):
    return _out(_workspace(db, workspace_id))


@router.post("", response_model=schemas.VerificationOut, status_code=201)
def ask_for_verification(
    request: Request,
    workspace_id: int,
    payload: schemas.VerificationAsk,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("settings.edit")),
):
    workspace = _workspace(db, workspace_id)
    if verification.is_verified(workspace):
        raise HTTPException(status_code=409, detail="Your association is already verified.")
    require_confirmed_owner(db, workspace_id, membership.user_id)
    enforce(request, "ask-verification", limit=5, window=86_400, key=str(workspace_id),
            message="You've asked a few times today. Try again tomorrow.")
    user = db.find_by_id("users", membership.user_id)
    verification.ask(db, workspace, user, school=payload.school.strip(), proof=payload.proof.strip(), link=payload.link)
    for email in sorted(verification.team_emails()):
        run_in_background("verification-request-email", send_verification_request_email, to_email=email, workspace_name=workspace.name)
    return _out(_workspace(db, workspace_id))


@team_router.get("", response_model=list[schemas.VerificationReviewOut])
def list_for_review(db: MongoStore = Depends(get_db), _reviewer: models.User = Depends(verification.require_team)):
    """Waiting ones first, oldest at the top, then the ones already decided."""
    rows = db.find_many("workspaces", {"verification.status": {"$exists": True}})
    rows.sort(key=lambda row: (row["verification"]["status"] != verification.PENDING, row["verification"].get("requested_at")))
    owners = db.find_by_ids("users", (row.get("owner_user_id") for row in rows))
    out = []
    for row in rows[:200]:
        record, owner = row["verification"], owners.get(row.get("owner_user_id"))
        out.append(schemas.VerificationReviewOut(
            workspace_id=row.id, name=row.name, slug=row.slug, status=verification.state(row),
            school=record.get("school"), proof=record.get("proof"), link=record.get("link"), reason=record.get("reason"),
            requested_at=record.get("requested_at"), created_at=row.created_at,
            owner_name=owner.full_name if owner else None, owner_email=owner.email if owner else None,
            owner_email_confirmed=bool(owner and owner.get("email_verified")),
            members=db.count("workspace_members", {"workspace_id": row.id, "status": "active"}),
        ))
    return out


@team_router.post("/{workspace_id}", response_model=schemas.VerificationOut)
def decide(
    workspace_id: int,
    payload: schemas.VerificationDecision,
    db: MongoStore = Depends(get_db),
    reviewer: models.User = Depends(verification.require_team),
):
    workspace = _workspace(db, workspace_id)
    if not workspace.get("verification"):
        raise HTTPException(status_code=409, detail="This association hasn't asked to be verified.")
    if (payload.name, payload.slug) != (workspace.name, workspace.slug):
        raise HTTPException(status_code=409, detail="They changed their name or web address while you were looking. Refresh the page and check again.")
    if not payload.approve and not (payload.reason or "").strip():
        raise HTTPException(status_code=422, detail="Say why, so they know what to fix.")
    reason = (payload.reason or "").strip() or None
    verification.decide(db, workspace, reviewer, approve=payload.approve, reason=reason)
    revalidate_path(f"/portal/{workspace.slug}")
    owner = db.find_by_id("users", workspace.get("owner_user_id"))
    if owner:
        title = f"{workspace.name} is now verified" if payload.approve else f"We couldn't verify {workspace.name} yet"
        body = "People will see a Verified badge on your public pages." if payload.approve else reason
        notify(db, workspace.id, owner.id, title=title, body=body, link=f"/{workspace.slug}/settings/workspace")
        if has_inbox(owner):
            run_in_background("verification-decision-email", send_verification_decision_email, to_email=owner.email,
                              workspace_slug=workspace.slug, title=title, body=body)
    return _out(_workspace(db, workspace_id))
