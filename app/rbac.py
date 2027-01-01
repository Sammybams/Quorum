from fastapi import Depends, Header, HTTPException, Request

from . import models
from .addresses import find_workspace
from .database import MongoStore, get_db
from .security import decode_access_token


OWNER_PERMISSIONS = [
    "dashboard.view",
    "members.view",
    "members.invite",
    "members.edit",
    "members.remove",
    "dues.view",
    "dues.manage",
    "dues.confirm_payment",
    "events.view",
    "events.manage",
    "events.attendance",
    "meetings.view",
    "meetings.manage",
    "meetings.publish_minutes",
    "tasks.view",
    "tasks.assign",
    "tasks.manage_all",
    "campaigns.view",
    "campaigns.manage",
    "campaigns.confirm_contribution",
    "reports.view",
    "reports.generate",
    "budgets.view",
    "budgets.manage",
    "announcements.view",
    "announcements.publish",
    "settings.view",
    "settings.edit",
    "roles.manage",
    "billing.manage",
    "integrations.manage",
    "ownership.transfer",
]

SECRETARY_PERMISSIONS = [
    "dashboard.view",
    "members.view",
    "members.invite",
    "dues.view",
    "events.view",
    "meetings.view",
    "meetings.manage",
    "meetings.publish_minutes",
    "tasks.view",
    "tasks.assign",
    "campaigns.view",
    "reports.view",
    "reports.generate",
    "budgets.view",
    "announcements.view",
    "announcements.publish",
    "settings.view",
]

CORE_MEMBER_PERMISSIONS = [
    "dashboard.view",
    "members.view",
    "dues.view",
    "events.view",
    "meetings.view",
    "tasks.view",
    "campaigns.view",
    "reports.view",
    "announcements.view",
]

DEFAULT_ROLE_DEFINITIONS = [
    ("owner", "Super Admin", "Primary workspace owner role with full access to every module and setting.", OWNER_PERMISSIONS, True),
    ("secretary", "Secretary", "System secretary role for meetings, minutes, and announcements.", SECRETARY_PERMISSIONS, True),
    ("core_member", "Core Member", "General member role with personal read access.", CORE_MEMBER_PERMISSIONS, False),
]


def ensure_default_roles(db: MongoStore, workspace_id: int) -> dict[str, models.Role]:
    roles: dict[str, models.Role] = {}
    keys = [definition[0] for definition in DEFAULT_ROLE_DEFINITIONS]
    existing = {role.key: role for role in db.find_many("roles", {"workspace_id": workspace_id, "key": {"$in": keys}})}
    for key, name, description, permissions, is_system_role in DEFAULT_ROLE_DEFINITIONS:
        role = existing.get(key)
        if role is None:
            role = db.insert(
                "roles",
                {
                    "workspace_id": workspace_id,
                    "key": key,
                    "name": name,
                    "description": description,
                    "is_system_role": is_system_role,
                    "permissions": sorted(set(permissions)),
                },
            )
        elif role.get("is_system_role"):
            changed = False
            if role.name != name:
                role["name"] = name
                changed = True
            if role.get("description") != description:
                role["description"] = description
                changed = True
            normalized_permissions = sorted(set(permissions))
            if sorted(role.get("permissions", [])) != normalized_permissions:
                role["permissions"] = normalized_permissions
                changed = True
            if changed:
                db.save("roles", role)
        roles[key] = role
    return roles


def hydrate_user(db: MongoStore, user: models.User) -> models.User:
    """Attach active memberships with their workspace and role (3 round trips regardless of count)."""
    memberships = db.find_many("workspace_members", {"user_id": user.id, "status": "active"})
    workspaces = db.find_by_ids("workspaces", (m.workspace_id for m in memberships))
    roles = db.find_by_ids("roles", (m.role_id for m in memberships))
    for membership in memberships:
        membership.user = user
        membership.workspace = workspaces.get(membership.workspace_id)
        membership.role = roles.get(membership.role_id)
    user.workspace_memberships = memberships
    return user


def hydrate_membership(db: MongoStore, membership: models.WorkspaceMember) -> models.WorkspaceMember:
    membership.user = db.find_by_id("users", membership.user_id)
    membership.workspace = db.find_by_id("workspaces", membership.workspace_id)
    membership.role = db.find_by_id("roles", membership.role_id)
    return membership


def get_current_user(
    authorization: str | None = Header(default=None),
    db: MongoStore = Depends(get_db),
) -> models.User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing access token")

    payload = decode_access_token(authorization.split(" ", 1)[1])
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")
    if db.find_one("revoked_tokens", {"jti": payload.get("jti")}):
        raise HTTPException(status_code=401, detail="Access token has been revoked")

    user = db.find_by_id("users", int(payload["sub"]))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    # A password reset signs every device out, including one a thief is using.
    if int(payload.get("iat", 0)) < int(user.get("password_changed_at") or 0):
        raise HTTPException(status_code=401, detail="Your password was changed. Sign in again.")
    # So does turning on two-step sign-in: older sessions never passed the second step.
    if int(payload.get("iat", 0)) < int(user.get("signed_out_at") or 0):
        raise HTTPException(status_code=401, detail="Sign in again.")
    # Not hydrated here: most endpoints only need the user id. Call hydrate_user() where memberships are needed.
    return user


# Anyone can open the shared demo, as its owner. Changes that would reach people or places outside it
# (emails, short links, bank and Google accounts) or lock other visitors out are switched off there.
DEMO_BLOCKED = {
    "members.invite", "members.edit", "members.remove", "roles.manage", "settings.edit",
    "billing.manage", "integrations.manage", "ownership.transfer",
}
DEMO_MESSAGE = "This is a shared demo, so that's switched off here. Create your own workspace to use it."


def can_grant(membership: models.WorkspaceMember, role: models.Role) -> bool:
    """Whether this role has nothing the member doesn't already have."""
    return set(role.permissions) <= set(membership.role.permissions)


def require_can_grant(membership: models.WorkspaceMember, *roles: models.Role | None) -> None:
    """Stop anyone handing out, or taking over, more access than they have themselves."""
    if any(role is not None and not can_grant(membership, role) for role in roles):
        raise HTTPException(status_code=403, detail="That role can do more than yours, so only someone with that access can give or change it.")


def active_membership(db: MongoStore, user: models.User, workspace_id: int) -> models.WorkspaceMember:
    membership = db.find_one("workspace_members", {"workspace_id": workspace_id, "user_id": user.id, "status": "active"})
    if not membership:
        raise HTTPException(status_code=403, detail="Insufficient permission")
    return membership


def require_member_id(db: MongoStore, workspace_id: int, member_id: int | None, *, current: int | None = None) -> None:
    """Refuse ids from other workspaces, which would otherwise reveal those members' names, and people who
    were removed (unless the work was already theirs: `current`)."""
    if member_id is None or member_id == current:
        return
    if not db.find_one("workspace_members", {"workspace_id": workspace_id, "id": member_id, "status": "active"}):
        raise HTTPException(status_code=404, detail="Member not found")


def authorize_workspace_member(
    db: MongoStore, user: models.User, workspace_id: int, permission: str, *, writing: bool = False
) -> models.WorkspaceMember:
    # Two round trips on the hot path. Default roles are only (re)seeded when the role is missing;
    # system-role permission updates are applied at sign-in (see auth._auth_response).
    membership = active_membership(db, user, workspace_id)
    membership.role = db.find_by_id("roles", membership.role_id)
    if membership.role is None:
        ensure_default_roles(db, workspace_id)
        membership.role = db.find_by_id("roles", membership.role_id)
    if not membership.role or permission not in membership.role.permissions:
        raise HTTPException(status_code=403, detail="Insufficient permission")
    if writing and permission in DEMO_BLOCKED and membership.get("is_demo"):
        raise HTTPException(status_code=403, detail=DEMO_MESSAGE)
    return membership


# What someone can do that sends messages to people. Any one of these lets them connect their own Google account,
# so those messages come from them.
SENDS_AS_THEMSELVES = ("meetings.manage", "tasks.assign", "announcements.publish", "members.invite")


def require_can_send_as_themselves(
    workspace_id: int, user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)
) -> models.WorkspaceMember:
    membership = active_membership(db, user, workspace_id)
    membership.role = db.find_by_id("roles", membership.role_id)
    if not membership.role or not set(SENDS_AS_THEMSELVES) & set(membership.role.permissions):
        raise HTTPException(status_code=403, detail="Insufficient permission")
    return membership


def require_workspace_permission(permission: str):
    def dependency(
        request: Request,
        workspace_id: int,
        user: models.User = Depends(get_current_user),
        db: MongoStore = Depends(get_db),
    ) -> models.WorkspaceMember:
        return authorize_workspace_member(db, user, workspace_id, permission, writing=request.method != "GET")

    return dependency


def require_workspace_permission_by_slug(permission: str):
    """Same as require_workspace_permission, for routes keyed by workspace slug. Returns (workspace, membership)."""

    def dependency(
        slug: str,
        user: models.User = Depends(get_current_user),
        db: MongoStore = Depends(get_db),
    ) -> tuple[models.Workspace, models.WorkspaceMember]:
        workspace = find_workspace(db, slug)
        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")
        return workspace, authorize_workspace_member(db, user, workspace.id, permission)

    return dependency
