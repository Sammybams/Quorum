from fastapi import APIRouter, Depends, HTTPException, Query

from .. import schemas
from ..database import DESC, MongoStore, get_db
from ..pagination import PageParams, page_params, paged
from ..rbac import get_current_user, require_member_id, require_workspace_permission
from ..task_notices import tell_assignees

router = APIRouter(prefix="/workspaces/{workspace_id}/tasks", tags=["tasks"])


def _task_out(db: MongoStore, task, assignee_name: str | None | bool = False, *, me: int | None = None) -> schemas.TaskOut:
    if assignee_name is False:  # not looked up by the caller
        member = db.find_by_id("workspace_members", task.get("assigned_to_member_id"))
        user = db.find_by_id("users", member.user_id) if member else None
        assignee_name = user.full_name if user else None
    return schemas.TaskOut(
        id=task.id,
        workspace_id=task.workspace_id,
        title=task.title,
        description=task.get("description"),
        assigned_to_member_id=task.get("assigned_to_member_id"),
        assigned_to_name=assignee_name,
        due_date=task.get("due_date"),
        priority=task.get("priority", "medium"),
        status=task.get("status", "todo"),
        mine=me is not None and task.get("assigned_to_member_id") == me,
        linked_module=task.get("linked_module"),
        linked_id=task.get("linked_id"),
        created_by_user_id=task.get("created_by_user_id"),
        created_at=task.created_at,
    )


def _tasks_out(db: MongoStore, tasks, me: int) -> list[schemas.TaskOut]:
    """Two queries for the whole page instead of two per task."""
    members = db.find_by_ids("workspace_members", (task.get("assigned_to_member_id") for task in tasks))
    users = db.find_by_ids("users", (member.user_id for member in members.values()))
    out = []
    for task in tasks:
        member = members.get(task.get("assigned_to_member_id"))
        user = users.get(member.user_id) if member else None
        out.append(_task_out(db, task, user.full_name if user else None, me=me))
    return out


def keep_action_item_in_step(db: MongoStore, task) -> None:
    """A task from a meeting is also listed on the meeting's page."""
    if task.get("action_item_id"):
        same = {key: task.get(key) for key in ("assigned_to_member_id", "due_date", "status")}
        db.update_one("action_items", {"id": task.action_item_id, "workspace_id": task.workspace_id}, {**same, "description": task.title})


@router.get("", response_model=schemas.Page[schemas.TaskOut])
def list_tasks(
    workspace_id: int,
    status: str | None = Query(None, max_length=40, description="Only tasks with this status."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("tasks.view")),
):
    query: dict = {"workspace_id": workspace_id}
    if status:
        query["status"] = status
    tasks = db.find_many("tasks", query, sort=[("created_at", DESC), ("id", DESC)], limit=page.limit, skip=page.offset)
    return schemas.Page(items=_tasks_out(db, tasks, membership.id), total=db.count("tasks", query), limit=page.limit, offset=page.offset)


@router.get("/my", response_model=schemas.Page[schemas.TaskOut])
def my_tasks(
    workspace_id: int,
    page: PageParams = Depends(page_params),
    user=Depends(get_current_user),
    db: MongoStore = Depends(get_db),
):
    membership = db.find_one("workspace_members", {"workspace_id": workspace_id, "user_id": user.id, "status": "active"})
    if not membership:
        raise HTTPException(status_code=403, detail="Membership not found")
    return paged(
        db, "tasks", {"workspace_id": workspace_id, "assigned_to_member_id": membership.id}, [("created_at", DESC)], page,
        out=lambda rows: _tasks_out(db, rows, membership.id),
    )


@router.post("", response_model=schemas.TaskOut, status_code=201)
def create_task(
    workspace_id: int,
    payload: schemas.TaskCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("tasks.assign")),
):
    require_member_id(db, workspace_id, payload.assigned_to_member_id)
    task = db.insert(
        "tasks",
        {"workspace_id": workspace_id, "created_by_user_id": membership.user_id, **payload.model_dump()},
    )
    tell_assignees(db, workspace_id, membership.user_id, [task])
    return _task_out(db, task, me=membership.id)


@router.patch("/{task_id}", response_model=schemas.TaskOut)
def update_task(
    workspace_id: int,
    task_id: int,
    payload: schemas.TaskUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("tasks.assign")),
):
    task = db.find_one("tasks", {"id": task_id, "workspace_id": workspace_id})
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_member_id(db, workspace_id, payload.assigned_to_member_id, current=task.get("assigned_to_member_id"))
    owner_before = task.get("assigned_to_member_id")
    task.update(payload.model_dump(exclude_unset=True))
    task = db.save("tasks", task)
    keep_action_item_in_step(db, task)
    if task.get("assigned_to_member_id") != owner_before:
        tell_assignees(db, workspace_id, membership.user_id, [task])
    return _task_out(db, task, me=membership.id)


@router.post("/{task_id}/status", response_model=schemas.TaskOut)
def set_task_status(
    workspace_id: int,
    task_id: int,
    payload: schemas.TaskStatusUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("tasks.view")),
):
    """Say how a task is going: the person it belongs to, or anyone who gives out tasks."""
    task = db.find_one("tasks", {"id": task_id, "workspace_id": workspace_id})
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("assigned_to_member_id") != membership.id and "tasks.assign" not in membership.role.permissions:
        raise HTTPException(status_code=403, detail="Only the person this belongs to, or someone who gives out tasks, can change it.")
    task["status"] = payload.status
    task = db.save("tasks", task)
    keep_action_item_in_step(db, task)
    return _task_out(db, task, me=membership.id)
