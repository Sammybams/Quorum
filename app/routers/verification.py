"""Asking for the Verified badge, and the Quorum team's side of it."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import models, schemas, team, verification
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
    for _record, person in team.members(db):
        run_in_background("verification-request-email", send_verification_request_email, to_email=person.email, workspace_name=workspace.name)
    return _out(_workspace(db, workspace_id))


@team_router.get("", response_model=list[schemas.VerificationReviewOut])
def list_for_review(db: MongoStore = Depends(get_db), _reviewer: models.User = Depends(team.require_reviewer)):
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


def _file_out(item, names: dict) -> schemas.EvidenceFileOut:
    by = names.get(item.uploaded_by_user_id)
    return schemas.EvidenceFileOut(id=item.id, name=item.name, size=item.size, uploaded_by=by.full_name if by else None, created_at=item.created_at)


def _may_review(db: MongoStore, workspace_id: int, reviewer) -> None:
    """Nobody checks their own association, except a creator, who may be the only one there is."""
    if team.role_of(db, reviewer) != team.CREATOR and db.find_one("workspace_members", {"workspace_id": workspace_id, "user_id": reviewer.id}):
        raise HTTPException(status_code=403, detail="You belong to this association, so someone else on the team needs to check it.")


@team_router.get("/files/{file_id}")
def download_evidence(file_id: int, db: MongoStore = Depends(get_db), _reviewer: models.User = Depends(team.require_reviewer)):
    item = db.find_by_id("verification_files", file_id)
    if not item:
        raise HTTPException(status_code=404, detail="That file isn't here any more.")
    # Always a download, never shown as a page on our own address.
    return Response(bytes(item.data), media_type=item.content_type,
                    headers={"Content-Disposition": f'attachment; filename="evidence-{item.id}.{item.name.rsplit(".", 1)[-1]}"', "Cache-Control": "private, no-store"})


@team_router.get("/{workspace_id}", response_model=schemas.VerificationRecordOut)
def get_record(workspace_id: int, db: MongoStore = Depends(get_db), _reviewer: models.User = Depends(team.require_reviewer)):
    _workspace(db, workspace_id)
    reviews = verification.history(db, workspace_id)
    files = verification.files(db, {"workspace_id": workspace_id})
    names = db.find_by_ids("users", [item.uploaded_by_user_id for item in files] + [review.reviewer_user_id for review in reviews])
    return schemas.VerificationRecordOut(
        waiting_files=[_file_out(item, names) for item in files if item.review_id is None],
        reviews=[
            schemas.PastReviewOut(
                **{key: review.get(key) for key in ("id", "decision", "name", "slug", "checks", "public_note", "private_note", "reason", "created_at")},
                reviewer=names[review.reviewer_user_id].full_name if review.reviewer_user_id in names else None,
                files=[_file_out(item, names) for item in files if item.review_id == review.id],
            )
            for review in reviews
        ],
    )


@team_router.post("/{workspace_id}/files", response_model=schemas.EvidenceFileOut, status_code=201)
async def add_evidence(
    workspace_id: int,
    request: Request,
    name: str = Query(default="evidence", max_length=200),
    db: MongoStore = Depends(get_db),
    reviewer: models.User = Depends(team.require_reviewer),
):
    data = await request.body()

    def save():
        if not _workspace(db, workspace_id).get("verification"):
            raise HTTPException(status_code=409, detail="This association hasn't asked to be verified.")
        _may_review(db, workspace_id, reviewer)
        return _file_out(verification.add_file(db, workspace_id, reviewer, name=name, data=data), {reviewer.id: reviewer})

    return await run_in_threadpool(save)


@team_router.delete("/{workspace_id}/files/{file_id}")
def remove_evidence(workspace_id: int, file_id: int, db: MongoStore = Depends(get_db), _reviewer: models.User = Depends(team.require_reviewer)):
    """Only before a decision. After that, the file is part of the record."""
    if not db.delete_one("verification_files", {"id": file_id, "workspace_id": workspace_id, "review_id": None}):
        raise HTTPException(status_code=404, detail="That file is part of a decision, or isn't here any more.")
    return {"ok": True}


@team_router.post("/{workspace_id}", response_model=schemas.VerificationOut)
def decide(
    workspace_id: int,
    payload: schemas.VerificationDecision,
    db: MongoStore = Depends(get_db),
    reviewer: models.User = Depends(team.require_reviewer),
):
    workspace = _workspace(db, workspace_id)
    if not workspace.get("verification"):
        raise HTTPException(status_code=409, detail="This association hasn't asked to be verified.")
    if (payload.name, payload.slug) != (workspace.name, workspace.slug):
        raise HTTPException(status_code=409, detail="They changed their name or web address while you were looking. Refresh the page and check again.")
    _may_review(db, workspace_id, reviewer)
    reason = (payload.reason or "").strip() or None
    verification.decide(
        db, workspace, reviewer, approve=payload.approve, reason=reason,
        checks=list({item.kind: item.model_dump() for item in payload.checks}.values()),
        public_note=(payload.public_note or "").strip() or None, private_note=(payload.private_note or "").strip() or None,
    )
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
