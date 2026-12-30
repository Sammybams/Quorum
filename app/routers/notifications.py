from datetime import datetime

from fastapi import APIRouter, Depends

from .. import models, schemas
from ..database import DESC, MongoStore, get_db
from ..rbac import active_membership, get_current_user

router = APIRouter(prefix="/workspaces/{workspace_id}/notifications", tags=["notifications"])
SHOWN = 20


@router.get("", response_model=schemas.NotificationsOut)
def list_notifications(workspace_id: int, db: MongoStore = Depends(get_db), user: models.User = Depends(get_current_user)):
    """This person's latest news in the workspace, and how much of it is new."""
    active_membership(db, user, workspace_id)
    mine = {"workspace_id": workspace_id, "user_id": user.id}
    return schemas.NotificationsOut(
        items=db.find_many("notifications", mine, sort=[("created_at", DESC), ("id", DESC)], limit=SHOWN),
        unread=db.count("notifications", {**mine, "read_at": None}),
    )


@router.post("/read", response_model=schemas.AuthStatusResponse)
def mark_notifications_read(workspace_id: int, db: MongoStore = Depends(get_db), user: models.User = Depends(get_current_user)):
    active_membership(db, user, workspace_id)
    db.update_many("notifications", {"workspace_id": workspace_id, "user_id": user.id, "read_at": None}, {"read_at": datetime.utcnow()})
    return schemas.AuthStatusResponse(message="All read.")
