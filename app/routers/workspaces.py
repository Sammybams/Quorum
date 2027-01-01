from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import schemas, two_step
from ..addresses import find_workspace, move, require_free
from ..database import DESC, MongoStore, get_db
from ..dues_standing import STARTED, CurrentStanding
from ..email import email_configured
from ..membership import sync_workspace_members_from_legacy
from ..new_workspace import start_workspace
from ..rate_limit import enforce
from ..rbac import DEMO_MESSAGE, active_membership, ensure_default_roles, get_current_user, hydrate_user, require_workspace_permission, require_workspace_permission_by_slug
from ..security import verify_password
from ..utils.revalidate import revalidate_path
from ..utils.urls import validate_public_slug

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
# Shared pool for fanning out independent read queries (pymongo clients are thread-safe).
_overview_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="overview")


@router.post("", response_model=schemas.WorkspaceOut)
def create_workspace(
    request: Request,
    payload: schemas.WorkspaceCreate,
    db: MongoStore = Depends(get_db),
    user=Depends(get_current_user),
):
    enforce(request, "create-workspace", limit=10, window=3600, key=str(user.id))
    if two_step.is_demo_user(db, user.id):
        raise HTTPException(status_code=403, detail=DEMO_MESSAGE)
    if email_configured() and not user.get("email_verified"):
        raise HTTPException(status_code=403, detail=f"Confirm your email first. Open the link we sent to {user.email}.")
    slug = validate_public_slug(payload.slug, kind="web")
    require_free(db, slug)
    workspace, _membership = start_workspace(
        db, user, name=payload.name, slug=slug, university=payload.university, body_type=payload.body_type,
        faculty=payload.faculty, admin_role=payload.admin_role, description=payload.description,
    )
    return workspace


@router.get("", response_model=list[schemas.WorkspaceOut])
def list_workspaces(user=Depends(get_current_user), db: MongoStore = Depends(get_db)):
    # Only the caller's own workspaces; never the whole tenant list.
    hydrate_user(db, user)
    return [membership.workspace for membership in user.workspace_memberships if membership.get("workspace")]


@router.get("/slug/{slug}", response_model=schemas.WorkspaceOut)
def get_workspace_by_slug(slug: str, db: MongoStore = Depends(get_db)):
    workspace = find_workspace(db, slug)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


@router.get("/slug/{slug}/overview", response_model=schemas.WorkspaceOverview)
def get_workspace_overview(
    slug: str,
    db: MongoStore = Depends(get_db),
    access=Depends(require_workspace_permission_by_slug("dashboard.view")),
):
    workspace, _membership = access
    sync_workspace_members_from_legacy(db, workspace)

    wid = workspace.id
    active_filter = {"workspace_id": wid, "status": "active"}
    newest = [("created_at", DESC)]
    # Event times are wall-clock strings in WAT ("YYYY-MM-DD HH:MM"), which sort as text.
    today = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")
    # The queries below are independent, so run them concurrently: the dashboard then costs
    # roughly one database round trip of latency instead of ~20 sequential ones.
    queries = {
        "members": lambda: db.count("workspace_members", active_filter),
        # Paid for the current (newest) cycle, among active members.
        "paid_members": lambda: CurrentStanding(db, wid).count_paid(
            db.collection("workspace_members").distinct("id", active_filter)
        ),
        "dues_cycles_count": lambda: db.count("dues_cycles", {"workspace_id": wid}),
        "events_count": lambda: db.count("events", {"workspace_id": wid}),
        "campaigns_count": lambda: db.count("campaigns", {"workspace_id": wid}),
        "links_count": lambda: db.count("short_links", {"workspace_id": wid}),
        "reports_count": lambda: db.count("reports", {"workspace_id": wid}),
        "tasks_count": lambda: db.count("tasks", {"workspace_id": wid}),
        "pending_tasks": lambda: db.count("tasks", {"workspace_id": wid, "status": {"$in": ["todo", "in_progress"]}}),
        "meetings_count": lambda: db.count("meetings", {"workspace_id": wid}),
        "events": lambda: db.find_many("events", {"workspace_id": wid}, sort=newest, limit=4),
        "upcoming_events": lambda: db.find_many(
            "events", {"workspace_id": wid, "starts_at": {"$gte": today}}, sort=[("starts_at", 1)], limit=4
        ),
        "payments": lambda: db.find_many(
            "dues_payments", {"workspace_id": wid, "status": {"$ne": STARTED}}, sort=newest, limit=5
        ),
        "meetings": lambda: db.find_many("meetings", {"workspace_id": wid}, sort=newest, limit=3),
        "announcements_recent": lambda: db.find_many("announcements", {"workspace_id": wid}, sort=newest, limit=3),
        "announcements_published": lambda: db.find_many(
            "announcements",
            {"workspace_id": wid, "status": "published"},
            sort=[("is_pinned", DESC), ("published_at", DESC)],
            limit=4,
        ),
        "reports": lambda: db.find_many("reports", {"workspace_id": wid}, sort=newest, limit=1),
        "campaigns": lambda: db.find_many("campaigns", {"workspace_id": wid}, sort=newest, limit=4),
        "dues_cycles": lambda: db.find_many("dues_cycles", {"workspace_id": wid}, sort=newest, limit=4),
        "links": lambda: db.find_many("short_links", {"workspace_id": wid}, sort=newest, limit=4),
    }
    futures = {key: _overview_pool.submit(fn) for key, fn in queries.items()}
    data = {key: future.result() for key, future in futures.items()}

    member_count = data["members"]
    paid_members = data["paid_members"]
    latest_report = data["reports"]
    recent_activity = []

    payments = data["payments"]
    # Names for the payment rows: members and cycles together, then the members' users.
    member_ids = [p.get("member_id") for p in payments if p.get("member_id")]
    members_future = _overview_pool.submit(
        db.find_many, "workspace_members", {"workspace_id": wid, "id": {"$in": member_ids}}
    )
    cycles_future = _overview_pool.submit(
        db.find_many, "dues_cycles", {"workspace_id": wid, "id": {"$in": [p.cycle_id for p in payments]}}
    )
    payer_members = {member.id: member for member in members_future.result()} if member_ids else {}
    user_ids = [m.user_id for m in payer_members.values() if m.get("user_id")]
    payer_users = {user.id: user for user in db.find_many("users", {"id": {"$in": user_ids}})} if user_ids else {}
    cycle_names = {cycle.id: cycle.name for cycle in cycles_future.result()}

    for event in data["events"][:3]:
        recent_activity.append(
            schemas.RecentActivityItem(
                type="event",
                title=event.title,
                description=f"{event.get('rsvp_count', 0)} RSVPs",
                created_at=event.created_at,
                entity_id=event.id,
            )
        )
    for payment in payments:
        member = payer_members.get(payment.get("member_id"))
        user = payer_users.get(member.get("user_id")) if member else None
        recent_activity.append(
            schemas.RecentActivityItem(
                type="dues_payment",
                title=cycle_names.get(payment.cycle_id, "Dues payment"),
                description=f"NGN {payment.amount:,.0f} · {payment.status}",
                created_at=payment.created_at,
                entity_id=payment.cycle_id,
                actor=user.full_name if user else None,
                amount=payment.amount,
                status=payment.status,
            )
        )
    for announcement in data["announcements_recent"]:
        recent_activity.append(
            schemas.RecentActivityItem(
                type="announcement",
                title=announcement.title,
                description=announcement.get("status", "published").title(),
                created_at=announcement.created_at,
                entity_id=announcement.id,
                status=announcement.get("status", "published"),
            )
        )
    for meeting in data["meetings"]:
        recent_activity.append(
            schemas.RecentActivityItem(
                type="meeting",
                title=meeting.title,
                # The raw wall-clock time; the dashboard formats it.
                description=meeting.get("scheduled_for") or "",
                created_at=meeting.created_at,
                entity_id=meeting.id,
                status=meeting.get("status"),
            )
        )
    if latest_report:
        report = latest_report[0]
        recent_activity.append(
            schemas.RecentActivityItem(
                type="report",
                title=report.title,
                description=f"{report.get('overall_grade') or report.get('status', 'pending').title()} report",
                created_at=report.get("generated_at") or report.created_at,
                entity_id=report.id,
                status=report.get("status"),
            )
        )
    recent_activity = sorted(recent_activity, key=lambda item: item.created_at, reverse=True)[:12]

    return schemas.WorkspaceOverview(
        workspace=workspace,
        counts=schemas.DashboardCounts(
            members=member_count,
            dues_cycles=data["dues_cycles_count"],
            events=data["events_count"],
            campaigns=data["campaigns_count"],
            links=data["links_count"],
            reports=data["reports_count"],
            paid_members=paid_members,
            pending_members=max(member_count - paid_members, 0),
            tasks=data["tasks_count"],
            pending_tasks=data["pending_tasks"],
            meetings=data["meetings_count"],
        ),
        recent_events=data["events"],
        upcoming_events=data["upcoming_events"],
        active_campaigns=data["campaigns"],
        dues_cycles=data["dues_cycles"],
        links=data["links"],
        announcements=data["announcements_published"],
        recent_activity=recent_activity,
        latest_report=schemas.WorkspaceLatestReport(
            id=latest_report[0].id,
            title=latest_report[0].title,
            period_label=latest_report[0].get("period_label"),
            status=latest_report[0].get("status", "pending"),
            overall_score=latest_report[0].get("overall_score"),
            overall_grade=latest_report[0].get("overall_grade"),
            generated_at=latest_report[0].get("generated_at"),
        )
        if latest_report
        else None,
    )


@router.get("/{workspace_id}", response_model=schemas.WorkspaceOut)
def get_workspace(workspace_id: int, user=Depends(get_current_user), db: MongoStore = Depends(get_db)):
    active_membership(db, user, workspace_id)
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


@router.patch("/{workspace_id}", response_model=schemas.WorkspaceOut)
def update_workspace(
    workspace_id: int,
    payload: schemas.WorkspaceUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("settings.edit")),
):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    values = payload.model_dump(exclude_unset=True)
    if values.get("slug"):
        move(db, workspace, values["slug"])
    if "name" in values and values["name"] is not None:
        workspace["name"] = values["name"].strip()
    if "description" in values:
        workspace["description"] = values["description"]

    saved = db.save("workspaces", workspace)
    for slug in {saved.slug, *(saved.get("former_slugs") or [])}:
        revalidate_path(f"/portal/{slug}")
    return saved


@router.post("/{workspace_id}/transfer-ownership", response_model=schemas.AuthStatusResponse)
def transfer_ownership(
    request: Request,
    workspace_id: int,
    payload: schemas.TransferOwnershipRequest,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("ownership.transfer")),
):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    two_step.require_set_up(db, membership.user_id)
    enforce(request, "confirm-password", limit=10, window=3600, key=str(membership.user_id))
    acting_user = db.find_by_id("users", membership.user_id)
    if not acting_user or not verify_password(payload.password, acting_user.get("password_hash")):
        raise HTTPException(status_code=401, detail="Password confirmation failed")

    target_membership = db.find_one("workspace_members", {"id": payload.target_member_id, "workspace_id": workspace_id, "status": "active"})
    if not target_membership:
        raise HTTPException(status_code=404, detail="Target member not found")

    owner_role = db.find_one("roles", {"workspace_id": workspace_id, "key": "owner"})
    fallback_role = db.find_one("roles", {"workspace_id": workspace_id, "id": payload.fallback_role_id}) if payload.fallback_role_id else db.find_one("roles", {"workspace_id": workspace_id, "key": "core_member"})
    if not owner_role or not fallback_role:
        raise HTTPException(status_code=404, detail="Required roles not found")
    two_step.confirm(request, db, acting_user, payload.code)

    current_owner_membership = db.find_one("workspace_members", {"workspace_id": workspace_id, "user_id": acting_user.id})
    if current_owner_membership:
        current_owner_membership["role_id"] = fallback_role.id
        current_owner_membership["is_general_member"] = fallback_role.key == "core_member"
        db.save("workspace_members", current_owner_membership)

    target_membership["role_id"] = owner_role.id
    target_membership["is_general_member"] = False
    db.save("workspace_members", target_membership)
    workspace["owner_user_id"] = target_membership.user_id
    db.save("workspaces", workspace)
    return schemas.AuthStatusResponse(message="Ownership transferred.")
