import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from .. import models, schemas
from ..database import DESC, MongoStore, get_db
from ..dues_standing import CurrentStanding
from ..pagination import PageParams, contains, page_params
from ..membership import role_key_from_input, sync_workspace_members_from_legacy
from ..rate_limit import enforce
from ..rbac import ensure_default_roles, require_can_grant, require_workspace_permission
from ..utils.csv_safe import csv_text

router = APIRouter(prefix="/workspaces/{workspace_id}/members", tags=["members"])


@router.post("", response_model=schemas.WorkspaceMemberOut)
def create_member(
    request: Request,
    workspace_id: int,
    payload: schemas.MemberCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("members.invite")),
):
    enforce(request, "add-member", limit=300, window=3600, key=str(membership.user_id))
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    roles = ensure_default_roles(db, workspace_id)
    role_key = role_key_from_input(payload.role)
    role = roles.get(role_key) or roles["core_member"]
    require_can_grant(membership, role)
    email = payload.email.strip().lower()

    user = db.find_one("users", {"email": email})
    if user is not None and user.get("password_hash") and role.key != "core_member":
        raise HTTPException(status_code=409, detail="This person already has a Quorum account. Send them an invitation for this role instead.")
    if user is None:
        user = db.insert(
            "users",
            {"full_name": payload.full_name.strip(), "email": email, "phone": None, "password_hash": None, "email_verified": False},
        )

    if db.find_one("workspace_members", {"workspace_id": workspace_id, "user_id": user.id}):
        raise HTTPException(status_code=409, detail="Member already belongs to this workspace")

    membership = db.insert(
        "workspace_members",
        {
            "workspace_id": workspace_id,
            "user_id": user.id,
            "role_id": role.id,
            "level": payload.level,
            "dues_status": "defaulter",
            "is_general_member": role.key == "core_member",
            "status": "active",
            "joined_at": user.created_at,
        },
    )

    db.insert(
        "members",
        {
            "workspace_id": workspace_id,
            "full_name": user.full_name,
            "email": user.email,
            "role": role.name,
            "level": payload.level,
            "dues_status": "defaulter",
        },
    )
    return _member_out(db, membership)


def member_filter(db: MongoStore, workspace_id: int, q: str | None) -> dict:
    query: dict = {"workspace_id": workspace_id}
    if q and q.strip():
        user_ids = db.collection("workspace_members").distinct("user_id", {"workspace_id": workspace_id})
        matches = db.collection("users").distinct(
            "id", {"id": {"$in": user_ids}, "$or": [{"full_name": contains(q)}, {"email": contains(q)}]}
        )
        query["user_id"] = {"$in": matches}
    return query


def members_out(db: MongoStore, memberships) -> list[schemas.WorkspaceMemberOut]:
    users = db.find_by_ids("users", (m.user_id for m in memberships))
    roles = db.find_by_ids("roles", (m.role_id for m in memberships))
    standing = CurrentStanding(db, memberships[0].workspace_id) if memberships else None
    return [
        _member_out(db, membership, users.get(membership.user_id), roles.get(membership.role_id), standing)
        for membership in memberships
        if users.get(membership.user_id) and roles.get(membership.role_id)
    ]


def _workspace_or_404(db: MongoStore, workspace_id: int):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


DUES_LABELS = {"paid": "Paid", "pending": "Pending", "unpaid": "Not paid", "none": "No dues yet"}

MEMBER_SORT = [("joined_at", DESC), ("created_at", DESC), ("id", DESC)]  # id keeps pages stable on ties


@router.get("", response_model=schemas.Page[schemas.WorkspaceMemberOut])
def list_members(
    workspace_id: int,
    q: str | None = Query(None, max_length=120, description="Search by name or email."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("members.view")),
):
    sync_workspace_members_from_legacy(db, _workspace_or_404(db, workspace_id))
    query = member_filter(db, workspace_id, q)
    memberships = db.find_many("workspace_members", query, sort=MEMBER_SORT, limit=page.limit, skip=page.offset)
    return schemas.Page(
        items=members_out(db, memberships), total=db.count("workspace_members", query), limit=page.limit, offset=page.offset
    )


@router.get("/export")
def export_members(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("members.view")),
):
    """Every member as CSV (the list page only loads one page at a time)."""
    workspace = _workspace_or_404(db, workspace_id)
    sync_workspace_members_from_legacy(db, workspace)
    memberships = db.find_many("workspace_members", {"workspace_id": workspace_id}, sort=MEMBER_SORT)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Name", "Level", "Role", "Dues", "Email"])
    for member in members_out(db, memberships):
        writer.writerow([
            csv_text(value)
            for value in (member.full_name, member.level, member.role, DUES_LABELS.get(member.dues_status, member.dues_status), member.email)
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{workspace.slug}-members.csv"'},
    )


@router.post("/{member_id}/transfer-role", response_model=schemas.AuthStatusResponse)
def transfer_role(
    workspace_id: int,
    member_id: int,
    payload: schemas.TransferRoleRequest,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("roles.manage")),
):
    outgoing = db.find_one("workspace_members", {"id": member_id, "workspace_id": workspace_id})
    target = db.find_one("workspace_members", {"id": payload.target_member_id, "workspace_id": workspace_id})
    role = db.find_one("roles", {"id": payload.role_id, "workspace_id": workspace_id})
    if not outgoing or not target or not role:
        raise HTTPException(status_code=404, detail="Role transfer target not found")
    fallback = db.find_one("roles", {"id": payload.outgoing_member_role_id, "workspace_id": workspace_id}) if payload.outgoing_member_role_id else None
    held = db.find_by_ids("roles", (outgoing.role_id, target.role_id))
    require_can_grant(membership, role, fallback, *held.values())
    owner_role = db.find_one("roles", {"workspace_id": workspace_id, "key": "owner"})
    after = {target.id: role.id, **({outgoing.id: fallback.id} if fallback else {})}
    owners = {m.id for m in db.find_many("workspace_members", {"workspace_id": workspace_id, "role_id": owner_role.id, "status": "active"})} if owner_role else set()
    if owners and not {m for m in owners | set(after) if after.get(m, owner_role.id) == owner_role.id}:
        raise HTTPException(status_code=409, detail="A workspace needs at least one owner. Transfer ownership first.")

    target["role_id"] = role.id
    target["is_general_member"] = role.key == "core_member"
    db.save("workspace_members", target)

    if fallback:
        outgoing["role_id"] = fallback.id
        outgoing["is_general_member"] = fallback.key == "core_member"
        db.save("workspace_members", outgoing)

    for task in db.find_many("tasks", {"workspace_id": workspace_id, "assigned_to_member_id": outgoing.id}):
        task["assigned_to_member_id"] = target.id
        db.save("tasks", task)

    return schemas.AuthStatusResponse(message="Role transferred.")


def _member_out(
    db: MongoStore,
    membership: models.WorkspaceMember,
    user: models.User | None = None,
    role: models.Role | None = None,
    standing: CurrentStanding | None = None,
) -> schemas.WorkspaceMemberOut:
    user = user or db.find_by_id("users", membership.user_id)
    standing = standing or CurrentStanding(db, membership.workspace_id)
    role = role or db.find_by_id("roles", membership.role_id)
    return schemas.WorkspaceMemberOut(
        id=membership.id,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        role_id=membership.role_id,
        full_name=user.full_name,
        email=user.email,
        role=role.name,
        role_key=role.key,
        level=membership.get("level"),
        dues_status=standing.of(membership.id),
        status=membership.get("status", "active"),
        is_general_member=membership.get("is_general_member", False),
        created_at=membership.get("joined_at") or membership.created_at,
    )
