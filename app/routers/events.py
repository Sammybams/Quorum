import base64
import binascii
import time
from datetime import datetime

from bson import Binary
from fastapi import APIRouter, Depends, HTTPException, Query

from .. import schemas
from ..database import DESC, MongoStore, get_db
from ..pagination import DEFAULT_LIMIT, PageParams, contains, page_params, paged
from ..rbac import require_workspace_permission
from ..utils.urls import normalize_slug

router = APIRouter(prefix="/workspaces/{workspace_id}/events", tags=["events"])


def _event_or_404(db: MongoStore, workspace_id: int, event_id: int):
    event = db.find_one("events", {"id": event_id, "workspace_id": workspace_id})
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


MAX_COVER_BYTES = 2 * 1024 * 1024
# Leading bytes of each accepted image type; the declared type alone isn't trusted.
COVER_SIGNATURES = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}


def _decode_cover(data_url: str) -> tuple[str, bytes]:
    header, _, encoded = data_url.partition(",")
    if not header.startswith("data:") or not header.endswith(";base64") or not encoded:
        raise HTTPException(status_code=422, detail="Upload the cover as an image file")
    content_type = header[len("data:") : -len(";base64")].lower()
    if content_type not in COVER_SIGNATURES:
        raise HTTPException(status_code=422, detail="Use a JPG, PNG or WebP image")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="That image couldn't be read")
    if len(data) > MAX_COVER_BYTES:
        raise HTTPException(status_code=413, detail="Cover image must be under 2 MB")
    if not data.startswith(COVER_SIGNATURES[content_type]) or (content_type == "image/webp" and data[8:12] != b"WEBP"):
        raise HTTPException(status_code=422, detail="That file isn't a valid image")
    return content_type, data


def _attendee_out(attendee) -> schemas.EventAttendeeOut:
    return schemas.EventAttendeeOut(
        id=attendee.id,
        event_id=attendee.event_id,
        workspace_id=attendee.workspace_id,
        member_id=attendee.get("member_id"),
        full_name=attendee.full_name,
        email=attendee.email,
        status=attendee.get("status", "registered"),
        rsvp_at=attendee.rsvp_at,
        checked_in_at=attendee.get("checked_in_at"),
    )


@router.post("", response_model=schemas.EventOut)
def create_event(
    workspace_id: int,
    payload: schemas.EventCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("events.manage")),
):
    if not db.find_by_id("workspaces", workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    values = payload.model_dump()
    values["slug"] = normalize_slug(values["slug"])
    if not values["slug"]:
        raise HTTPException(status_code=422, detail="Event address must contain letters or numbers")
    if db.find_one("events", {"workspace_id": workspace_id, "slug": values["slug"]}):
        raise HTTPException(status_code=409, detail="This workspace already has an event at that address")

    return db.insert(
        "events",
        {"workspace_id": workspace_id, "rsvp_count": 0, "created_by_user_id": membership.user_id, **values},
    )


@router.get("", response_model=schemas.Page[schemas.EventOut])
def list_events(
    workspace_id: int,
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.view")),
):
    return paged(db, "events", {"workspace_id": workspace_id}, [("created_at", DESC)], page)


@router.get("/{event_id}", response_model=schemas.EventDetailOut)
def get_event(
    workspace_id: int,
    event_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("events.view")),
):
    event = _event_or_404(db, workspace_id, event_id)
    # Attendee names/emails are only for members who manage attendance.
    can_view_attendees = "events.attendance" in membership.role.permissions
    if can_view_attendees:
        attendees = db.find_many("event_attendees", {"event_id": event.id}, sort=[("rsvp_at", DESC), ("id", DESC)], limit=DEFAULT_LIMIT)
    else:
        attendees = []
    return schemas.EventDetailOut(
        **event,
        attendees=[_attendee_out(attendee) for attendee in attendees],
        attendee_count=db.count("event_attendees", {"event_id": event.id}),
        checked_in_count=db.count("event_attendees", {"event_id": event.id, "checked_in_at": {"$ne": None}}),
        can_view_attendees=can_view_attendees,
    )


@router.patch("/{event_id}", response_model=schemas.EventOut)
def update_event(
    workspace_id: int,
    event_id: int,
    payload: schemas.EventUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.manage")),
):
    event = _event_or_404(db, workspace_id, event_id)
    values = payload.model_dump(exclude_unset=True)
    for field in ("title", "starts_at", "event_type"):
        if field in values:
            values[field] = (values[field] or "").strip()
            if not values[field]:
                raise HTTPException(status_code=422, detail=f"{field.replace('_', ' ').capitalize()} can't be empty")
    for field in ("venue", "description"):
        if field in values and values[field] is not None:
            values[field] = values[field].strip() or None
    if values.get("rsvp_enabled") is None:
        values.pop("rsvp_enabled", None)
    event.update(values)
    return db.save("events", event)


@router.delete("/{event_id}")
def delete_event(
    workspace_id: int,
    event_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.manage")),
):
    _event_or_404(db, workspace_id, event_id)
    db.delete_one("events", {"id": event_id, "workspace_id": workspace_id})
    db.delete_many("event_attendees", {"event_id": event_id})
    db.delete_many("event_covers", {"event_id": event_id})
    return {"ok": True}


@router.put("/{event_id}/cover", response_model=schemas.EventOut)
def upload_event_cover(
    workspace_id: int,
    event_id: int,
    payload: schemas.EventCoverUpload,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.manage")),
):
    event = _event_or_404(db, workspace_id, event_id)
    content_type, data = _decode_cover(payload.data_url)
    cover = db.find_one("event_covers", {"event_id": event.id}) or {"event_id": event.id, "workspace_id": workspace_id}
    cover.update({"content_type": content_type, "data": Binary(data), "size": len(data), "updated_at": datetime.utcnow()})
    db.save("event_covers", cover)
    # Served by the public router; the version busts browser and CDN caches when the cover changes.
    event["thumbnail_url"] = f"/public/events/{event.id}/cover?v={int(time.time())}"
    return db.save("events", event)


@router.delete("/{event_id}/cover", response_model=schemas.EventOut)
def remove_event_cover(
    workspace_id: int,
    event_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.manage")),
):
    event = _event_or_404(db, workspace_id, event_id)
    db.delete_many("event_covers", {"event_id": event.id})
    event["thumbnail_url"] = None
    return db.save("events", event)


@router.post("/{event_id}/rsvp", response_model=schemas.EventAttendeeOut, status_code=201)
def rsvp_to_event(
    workspace_id: int,
    event_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("events.view")),
):
    event = _event_or_404(db, workspace_id, event_id)
    attendee = db.find_one("event_attendees", {"event_id": event.id, "member_id": membership.id})
    if attendee:
        return _attendee_out(attendee)
    user = db.find_by_id("users", membership.user_id)
    attendee = db.insert(
        "event_attendees",
        {
            "event_id": event.id,
            "workspace_id": workspace_id,
            "member_id": membership.id,
            "full_name": user.full_name if user else "Member",
            "email": user.email if user else "",
            "status": "registered",
            "rsvp_at": datetime.utcnow(),
            "checked_in_at": None,
        },
    )
    db.increment("events", {"id": event.id}, "rsvp_count", 1)
    return _attendee_out(attendee)


@router.delete("/{event_id}/rsvp")
def cancel_rsvp(
    workspace_id: int,
    event_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("events.view")),
):
    event = _event_or_404(db, workspace_id, event_id)
    deleted = db.delete_one("event_attendees", {"event_id": event.id, "member_id": membership.id})
    if deleted:
        db.increment("events", {"id": event.id}, "rsvp_count", -1)
    return {"ok": True}


@router.get("/{event_id}/attendees", response_model=schemas.Page[schemas.EventAttendeeOut])
def list_attendees(
    workspace_id: int,
    event_id: int,
    q: str | None = Query(None, max_length=120, description="Search by name or email."),
    checked_in: bool | None = Query(None, description="true: only people checked in; false: only those not in yet."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.attendance")),
):
    event = _event_or_404(db, workspace_id, event_id)
    query: dict = {"event_id": event.id}
    if q and q.strip():
        query["$or"] = [{"full_name": contains(q)}, {"email": contains(q)}]
    if checked_in is True:
        query["checked_in_at"] = {"$ne": None}
    elif checked_in is False:
        query["checked_in_at"] = None
    attendees = db.find_many("event_attendees", query, sort=[("rsvp_at", DESC), ("id", DESC)], limit=page.limit, skip=page.offset)
    return schemas.Page(
        items=[_attendee_out(attendee) for attendee in attendees],
        total=db.count("event_attendees", query),
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/{event_id}/check-in/{attendee_id}", response_model=schemas.EventAttendeeOut)
def check_in_attendee(
    workspace_id: int,
    event_id: int,
    attendee_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.attendance")),
):
    _event_or_404(db, workspace_id, event_id)
    attendee = db.find_one("event_attendees", {"id": attendee_id, "event_id": event_id, "workspace_id": workspace_id})
    if not attendee:
        raise HTTPException(status_code=404, detail="Attendee not found")
    attendee["status"] = "checked_in"
    attendee["checked_in_at"] = datetime.utcnow()
    attendee = db.save("event_attendees", attendee)
    return _attendee_out(attendee)


@router.get("/analytics/summary", response_model=schemas.EventAnalyticsOut)
def event_analytics(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("events.attendance")),
):
    events = db.find_many("events", {"workspace_id": workspace_id})
    attendees = db.find_many("event_attendees", {"workspace_id": workspace_id})
    by_type: dict[str, int] = {}
    for event in events:
        label = event.get("event_type", "general")
        by_type[label] = by_type.get(label, 0) + 1
    return schemas.EventAnalyticsOut(
        total_events=len(events),
        total_rsvps=len(attendees),
        total_checked_in=sum(1 for attendee in attendees if attendee.get("checked_in_at")),
        by_type=[schemas.EventAnalyticsPoint(label=label, value=value) for label, value in sorted(by_type.items())],
    )
