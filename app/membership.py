import re
from datetime import datetime

from . import models
from .database import MongoStore
from .rbac import SENDS_AS_THEMSELVES, can_grant, ensure_default_roles


def sync_workspace_members_from_legacy(db: MongoStore, workspace: models.Workspace) -> None:
    # People who were removed keep their old record, marked, so it can't bring them back.
    legacy_members = db.find_many("members", {"workspace_id": workspace.id, "removed_at": None})
    if not legacy_members:
        return

    # Fast path (3 round trips): bail out when every legacy row already has a user and a membership.
    emails = {member.email.strip().lower() for member in legacy_members if member.get("email")}
    users_by_email = {user.email: user for user in db.find_many("users", {"email": {"$in": sorted(emails)}})}
    member_user_ids = {
        membership.user_id
        for membership in db.find_many(
            "workspace_members",
            {"workspace_id": workspace.id, "user_id": {"$in": [user.id for user in users_by_email.values()]}},
        )
    }
    if all(email in users_by_email and users_by_email[email].id in member_user_ids for email in emails):
        return

    roles = ensure_default_roles(db, workspace.id)
    for legacy_member in legacy_members:
        email = legacy_member.email.strip().lower()
        user = users_by_email.get(email)
        if user is not None and user.id in member_user_ids:
            continue
        if user is not None and user.get("password_hash") and not user.get("email_verified"):
            continue  # anyone can sign up with someone else's email; wait until they prove it's theirs
        if user is None:
            user = db.insert(
                "users",
                {
                    "full_name": legacy_member.full_name,
                    "email": email,
                    "phone": None,
                    "password_hash": None,
                    "email_verified": False,
                },
            )
            users_by_email[email] = user

        membership = db.find_one("workspace_members", {"workspace_id": workspace.id, "user_id": user.id})
        if membership is None:
            role_key = role_key_from_input(legacy_member.role)
            db.insert(
                "workspace_members",
                {
                    "workspace_id": workspace.id,
                    "user_id": user.id,
                    "role_id": roles[role_key].id,
                    "level": legacy_member.get("level"),
                    "dues_status": legacy_member.get("dues_status", "defaulter"),
                    "is_general_member": role_key == "core_member",
                    "status": "active",
                    "joined_at": legacy_member.get("created_at") or datetime.utcnow(),
                },
            )
        member_user_ids.add(user.id)


def end_membership_access(db: MongoStore, membership: models.WorkspaceMember, user: models.User) -> None:
    """Close the ways back in for someone just removed: old member records and open sign-ins."""
    mark_old_records(db, membership.workspace_id, user, datetime.utcnow())
    db.delete_one("integrations", {"workspace_id": membership.workspace_id, "provider": f"google_user:{user.id}"})  # their own Google account
    db.update_many("auth_sessions", {"member_id": membership.id, "revoked_at": None}, {"revoked_at": datetime.utcnow()})


def mark_old_records(db: MongoStore, workspace_id: int, user: models.User, removed_at: datetime | None) -> None:
    same_email = {"$regex": rf"^\s*{re.escape(user.email)}\s*$", "$options": "i"}
    db.update_many("members", {"workspace_id": workspace_id, "email": same_email}, {"removed_at": removed_at})


def restore_membership(db: MongoStore, membership: models.WorkspaceMember, role: models.Role, user: models.User) -> models.WorkspaceMember:
    """Bring back someone who was removed. Same record, so their dues and attendance are still theirs."""
    membership["role_id"] = role.id
    membership["is_general_member"] = role.key == "core_member"
    membership["status"] = "active"
    membership["removed_at"] = membership["removed_by_user_id"] = None
    mark_old_records(db, membership.workspace_id, user, None)
    return db.save("workspace_members", membership)


def withdraw_invitations(
    db: MongoStore, workspace_id: int, user: models.User, held: models.Role | None, *, sent_to_them: bool
) -> tuple[int, int]:
    """Cancel invitations a departing officer sent or was sent, and any others or join links they could have copied.

    `held` is the role they are losing. It decides whose invitation links they were shown: those for roles it could give.

    Returns how many invitations and links were stopped.
    """
    whose = [{"invited_by_user_id": user.id}] + ([{"email": user.email}] if sent_to_them else [])
    could_invite = held is not None and "members.invite" in held.permissions
    if could_invite:
        holder = models.WorkspaceMember(role=held)
        roles = db.find_many("roles", {"workspace_id": workspace_id})
        # Their own role counts even if it was just edited to do something it couldn't before.
        whose.append({"role_id": {"$in": [role.id for role in roles if role.id == held.id or can_grant(holder, role)]}})
    invitations = db.update_many(
        "invitations", {"workspace_id": workspace_id, "status": "pending", "$or": whose}, {"status": "cancelled"}
    )
    # Anyone who can invite can copy join links, so there's no telling which ones they kept.
    links = db.update_many("invite_links", {"workspace_id": workspace_id, "is_active": True}, {"is_active": False}) if could_invite else 0
    return invitations, links


def withdraw_after_role_change(
    db: MongoStore, workspace_id: int, user: models.User, held: models.Role | None, role: models.Role
) -> tuple[int, int]:
    """Stop the invitations and join links someone could use to get back access their new role doesn't have.

    Returns how many invitations and links were stopped.
    """
    if not set(SENDS_AS_THEMSELVES) & set(role.permissions):  # nothing to send now, so forget the Google account they used for it
        db.delete_one("integrations", {"workspace_id": workspace_id, "provider": f"google_user:{user.id}"})
    if held is None or "members.invite" not in held.permissions:
        return 0, 0  # they couldn't see any
    if "members.invite" not in role.permissions:
        return withdraw_invitations(db, workspace_id, user, held, sent_to_them=False)
    if set(held.permissions) <= set(role.permissions):
        return 0, 0
    holder = models.WorkspaceMember(role=role)
    too_strong = [other.id for other in db.find_many("roles", {"workspace_id": workspace_id}) if not can_grant(holder, other)]
    # Whoever sent them: officers can read each other's invitations, and holding the link is enough to accept one.
    query = {"workspace_id": workspace_id, "role_id": {"$in": too_strong}}
    return (
        db.update_many("invitations", {**query, "status": "pending"}, {"status": "cancelled"}),
        db.update_many("invite_links", {**query, "is_active": True}, {"is_active": False}),
    )


def role_key_from_input(role: str | None) -> str:
    normalized = (role or "").strip().lower().replace(" ", "_")
    if normalized in {"owner", "president", "lead", "super_admin", "workspace_owner"}:
        return "owner"
    if normalized in {"secretary", "general_secretary", "scribe"}:
        return "secretary"
    return "core_member"
