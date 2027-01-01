"""Setting up an association, for a new account or for someone who already has one."""

from __future__ import annotations

from .database import MongoStore
from .rbac import ensure_default_roles

BODY_TYPES = {
    "department_body": "Department body",
    "faculty_body": "Faculty body",
    "student_union": "Student Union",
    "club_association": "Club or Association",
}
OFFICE_TITLES = {"president_lead": "President / Lead", "president": "President / Lead", "secretary": "Secretary"}


def readable_description(text: str | None) -> str | None:
    """Associations created earlier were described with our own codes, such as "department_body"."""
    if not text:
        return text
    return " · ".join(BODY_TYPES.get(part, part) for part in text.split(" · "))


def start_workspace(
    db: MongoStore, user, *, name: str, slug: str, university: str | None, body_type: str | None, faculty: str | None,
    admin_role: str | None, description: str | None = None,
):
    """Create the association with this person as its owner. Returns (workspace, membership)."""
    about = [(value or "").strip() for value in (university, BODY_TYPES.get(body_type or "", body_type), faculty)]
    workspace = db.insert(
        "workspaces",
        {
            "name": name.strip(),
            "slug": slug,
            "description": description or " · ".join(part for part in about if part) or None,
            "university": about[0] or None,
            "owner_user_id": user.id,
        },
    )
    owner_role = ensure_default_roles(db, workspace.id)["owner"]
    level = OFFICE_TITLES.get((admin_role or "").strip().lower(), "President / Lead")
    membership = db.insert(
        "workspace_members",
        {
            "workspace_id": workspace.id,
            "user_id": user.id,
            "role_id": owner_role.id,
            "level": level,
            "dues_status": "paid",
            "is_general_member": False,
            "status": "active",
        },
    )
    db.insert(
        "members",
        {
            "workspace_id": workspace.id,
            "full_name": user.full_name,
            "email": user.email,
            "role": owner_role.name,
            "level": level,
            "dues_status": "paid",
        },
    )
    return workspace, membership
