import re

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import models, schemas, two_step
from ..database import ASC, MongoStore, get_db
from ..membership import withdraw_after_role_change
from ..rbac import OWNER_PERMISSIONS, ensure_default_roles, require_can_grant, require_workspace_permission

router = APIRouter(prefix="/workspaces/{workspace_id}/roles", tags=["roles"])


@router.get("", response_model=list[schemas.RoleOut])
def list_roles(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("members.view")),
):
    ensure_default_roles(db, workspace_id)
    roles = db.find_many("roles", {"workspace_id": workspace_id}, sort=[("created_at", ASC)])
    mine = set(membership.role.permissions)
    can_give = bool(mine & {"members.invite", "members.edit"})
    return [_role_out(role, can_assign=can_give and set(role.permissions) <= mine) for role in roles]


@router.post("", response_model=schemas.RoleOut)
def create_role(
    workspace_id: int,
    payload: schemas.RoleCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("roles.manage")),
):
    if not db.find_by_id("workspaces", workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    _check_permissions(membership, payload.permissions)

    key = _slugify(payload.name)
    if db.find_one("roles", {"workspace_id": workspace_id, "key": key}):
        raise HTTPException(status_code=409, detail="Role already exists")

    role = db.insert(
        "roles",
        {
            "workspace_id": workspace_id,
            "key": key,
            "name": payload.name.strip(),
            "description": payload.description,
            "is_system_role": False,
            "permissions": sorted(set(payload.permissions)),
        },
    )
    return _role_out(role)


@router.patch("/{role_id}", response_model=schemas.RoleOut)
def update_role(
    request: Request,
    workspace_id: int,
    role_id: int,
    payload: schemas.RoleUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("roles.manage")),
):
    role = db.find_one("roles", {"workspace_id": workspace_id, "id": role_id})
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.key == "owner":
        raise HTTPException(status_code=403, detail="The owner role always has full access and can't be changed.")
    require_can_grant(membership, role)
    if payload.permissions is not None:
        _check_permissions(membership, payload.permissions)

    before = models.Role(id=role.id, permissions=list(role.permissions))
    if payload.name is not None:
        role["name"] = payload.name.strip()
        if not role.get("is_system_role") and role.key != "core_member":
            key = _slugify(payload.name)
            if key != role.key and db.find_one("roles", {"workspace_id": workspace_id, "key": key}):
                raise HTTPException(status_code=409, detail="Role already exists")
            role["key"] = key
    if payload.description is not None:
        role["description"] = payload.description
    if payload.permissions is not None:
        added = models.Role(permissions=sorted(set(payload.permissions) - set(role.permissions)))
        two_step.confirm_grant(request, db, membership.user_id, payload.code, added)  # people may already have this role
        role["permissions"] = sorted(set(payload.permissions))

    db.save("roles", role)
    if not set(before.permissions) <= set(role.permissions):
        # Everyone with this role just got a weaker one, so treat it like changing each person's role.
        holders = db.find_many("workspace_members", {"workspace_id": workspace_id, "role_id": role.id, "status": "active"})
        for user in db.find_by_ids("users", (holder.user_id for holder in holders)).values():
            withdraw_after_role_change(db, workspace_id, user, before, role)
    return _role_out(role)


def _check_permissions(membership: models.WorkspaceMember, permissions: list[str]) -> None:
    if not set(permissions) <= set(OWNER_PERMISSIONS):
        raise HTTPException(status_code=422, detail="Choose permissions from the list.")
    require_can_grant(membership, models.Role(permissions=permissions))


def _role_out(role: models.Role, *, can_assign: bool = False) -> schemas.RoleOut:
    return schemas.RoleOut(
        id=role.id,
        workspace_id=role.workspace_id,
        key=role.key,
        name=role.name,
        description=role.get("description"),
        is_system_role=role.get("is_system_role", False),
        permissions=role.permissions,
        can_assign=can_assign,
        created_at=role.created_at,
    )


def _slugify(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower())
    return normalized.strip("_") or "custom_role"
