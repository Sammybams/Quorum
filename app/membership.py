from datetime import datetime

from . import models
from .database import MongoStore
from .rbac import ensure_default_roles


def sync_workspace_members_from_legacy(db: MongoStore, workspace: models.Workspace) -> None:
    legacy_members = db.find_many("members", {"workspace_id": workspace.id})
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


def role_key_from_input(role: str | None) -> str:
    normalized = (role or "").strip().lower().replace(" ", "_")
    if normalized in {"owner", "president", "lead", "super_admin", "workspace_owner"}:
        return "owner"
    if normalized in {"secretary", "general_secretary", "scribe"}:
        return "secretary"
    return "core_member"
