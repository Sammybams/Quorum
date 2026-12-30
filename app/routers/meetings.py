from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool

from .. import schemas
from ..attendance import attendance_line, fill_in_minutes, match_people, names_present, section_in, set_present, speakers_in
from ..database import ASC, DESC, MongoStore, get_db, store
from ..jobs import INTERRUPTED_MESSAGE, is_stale, new_job_id, run_in_background
from ..meeting_invites import (
    SHOWN_TO_GUESTS, account_for, add_to_google, cancel_on_google, invited_users, is_over, tell_by_email, token_for, update_on_google, when_text,
)
from ..pagination import PageParams, page_params
from ..rbac import require_member_id, require_workspace_permission
from ..services.ai import MAX_TRANSCRIPT_CHARS, AIError, ai_block_message, ai_configured, generate_meeting_minutes, usage_logger
from ..services.fireflies import FirefliesError, fetch_fireflies_transcript
from ..task_notices import tell_assignees
from ..transcript_files import MAX_FILE_BYTES, TranscriptFileError, read_transcript_file
from .integrations import fireflies_api_key
from ..services.google import (
    GoogleIntegrationError,
    conference_participants,
    create_google_meet_space,
    google_doc_text,
    latest_conference_record_for_space,
    latest_transcript_for_conference,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/meetings", tags=["meetings"])
# What to do with a save, rather than something to keep on the meeting.
SAVE_OPTIONS = {"schedule_on_google", "google_account", "create_meet_link", "add_fireflies_notetaker"}


def _meeting_out(db: MongoStore, meeting, minutes=None) -> schemas.MeetingOut:
    return schemas.MeetingOut(
        id=meeting.id,
        workspace_id=meeting.workspace_id,
        title=meeting.title,
        meeting_type=meeting.get("meeting_type", "general"),
        scheduled_for=meeting.scheduled_for,
        venue=meeting.get("venue"),
        virtual_link=meeting.get("virtual_link"),
        agenda=meeting.get("agenda", []),
        quorum_threshold=meeting.get("quorum_threshold"),
        status=meeting.get("status", "draft"),
        transcript=meeting.get("transcript"),
        transcript_source=meeting.get("transcript_source"),
        attendee_count=meeting.get("attendee_count", 0),
        created_by_user_id=meeting.get("created_by_user_id"),
        created_at=meeting.created_at,
        virtual_link_provider=meeting.get("virtual_link_provider"),
        calendar_event_link=meeting.get("google_event_link"),
        duration_minutes=meeting.get("duration_minutes") or 60,
        minutes_state=_minutes_state(minutes),
    )


def _minutes_record(db: MongoStore, meeting_id: int):
    """This meeting's minutes, started now if it has none yet."""
    found = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if found:
        return found
    try:
        return db.insert("meeting_minutes", {"meeting_id": meeting_id, "ai_status": "pending", "decisions": []})
    except DuplicateKeyError:  # someone else started them a moment ago
        return db.find_one("meeting_minutes", {"meeting_id": meeting_id})


def _minutes_state(minutes) -> str:
    if not minutes:
        return "none"
    if minutes.get("ai_status") in {"generating", "published"}:
        return {"generating": "drafting", "published": "published"}[minutes.ai_status]
    return "draft" if minutes.get("summary") or minutes.get("content") else "none"


def _detail_out(db: MongoStore, meeting, membership, minutes=None) -> schemas.MeetingDetailOut:
    """The whole meeting, for this person: drafts and transcripts are for the people who write or publish minutes."""
    minutes = minutes or db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    minutes = _expire_stale_minutes(db, minutes)
    can_manage = "meetings.manage" in membership.role.permissions
    can_publish = "meetings.publish_minutes" in membership.role.permissions
    state = _minutes_state(minutes)
    may_read = can_manage or can_publish or state == "published"
    base = _meeting_out(db, meeting, minutes).model_dump()
    if not may_read:
        base.update(transcript=None, transcript_source=None)
    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)]) if may_read else []
    guests = meeting.get("guest_emails") or []
    return schemas.MeetingDetailOut(
        **base,
        minutes=_minutes_out(minutes) if minutes and may_read else None,
        action_items=[_action_item_out(db, item) for item in action_items],
        invite_members=bool(meeting.get("invite_members")),
        invitees=_invitees(db, meeting),
        present=_people(db, meeting.workspace_id, meeting.present_member_ids) if may_read and meeting.get("present_member_ids") is not None else None,
        present_others=(meeting.get("present_others") or []) if may_read else [],
        attendance_source=meeting.get("attendance_source"),
        attendance_line=attendance_line(db, meeting) if may_read else None,
        guest_emails=guests if can_manage else [],
        guest_count=len(guests),
        on_google=bool(meeting.get("google_event_id")),
        can_manage=can_manage,
        can_publish=can_publish,
    )


def _invitees(db: MongoStore, meeting) -> list[schemas.InviteeOut]:
    """The people picked by name. When every member is invited, saying so is enough."""
    if meeting.get("invite_members") or not meeting.get("invitee_member_ids"):
        return []
    return _people(db, meeting.workspace_id, meeting.invitee_member_ids, only_active=True)


def _people(db: MongoStore, workspace_id: int, member_ids: list[int], *, only_active: bool = False) -> list[schemas.InviteeOut]:
    query = {"workspace_id": workspace_id, "id": {"$in": member_ids}, **({"status": "active"} if only_active else {})}
    memberships = db.find_many("workspace_members", query)
    users = db.find_by_ids("users", (member.user_id for member in memberships))
    people = [schemas.InviteeOut(member_id=m.id, name=users[m.user_id].full_name) for m in memberships if m.user_id in users]
    return sorted(people, key=lambda person: person.name.lower())


def _clean_people(db: MongoStore, workspace_id: int, values: dict) -> None:
    """Keep only current members of this workspace, and each guest once."""
    if values.get("invite_members"):
        values["invitee_member_ids"] = []
    if values.get("invitee_member_ids"):
        query = {"workspace_id": workspace_id, "id": {"$in": values["invitee_member_ids"]}, "status": "active"}
        values["invitee_member_ids"] = sorted(member.id for member in db.find_many("workspace_members", query))
    if values.get("guest_emails"):
        values["guest_emails"] = sorted({address.lower() for address in values["guest_emails"]})


def _minutes_out(minutes) -> schemas.MeetingMinutesOut:
    return schemas.MeetingMinutesOut(
        id=minutes.id,
        meeting_id=minutes.meeting_id,
        summary=minutes.get("summary"),
        content=minutes.get("content"),
        attendance_summary=minutes.get("attendance_summary"),
        decisions=minutes.get("decisions", []),
        ai_status=minutes.get("ai_status", "draft"),
        generated_by_model=minutes.get("generated_by_model"),
        generated_at=minutes.get("generated_at"),
        generation_error=minutes.get("generation_error"),
        published_at=minutes.get("published_at"),
        published_by_user_id=minutes.get("published_by_user_id"),
        created_at=minutes.created_at,
        updated_at=minutes.get("updated_at") or minutes.created_at,
    )


def _action_item_out(db: MongoStore, item) -> schemas.ActionItemOut:
    member = db.find_by_id("workspace_members", item.get("assigned_to_member_id"))
    user = db.find_by_id("users", member.user_id) if member else None
    return schemas.ActionItemOut(
        id=item.id,
        meeting_id=item.meeting_id,
        description=item.description,
        assigned_to_member_id=item.get("assigned_to_member_id"),
        assigned_to_name=user.full_name if user else None,
        due_date=item.get("due_date"),
        status=item.get("status", "open"),
        generated_by=item.get("generated_by"),
        created_at=item.created_at,
    )


def _meeting_or_404(db: MongoStore, workspace_id: int, meeting_id: int):
    meeting = db.find_one("meetings", {"id": meeting_id, "workspace_id": workspace_id})
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return meeting


def _member_roster(db: MongoStore, workspace_id: int) -> list[dict]:
    members = db.find_many("workspace_members", {"workspace_id": workspace_id, "status": "active"})
    users = db.find_by_ids("users", (member.user_id for member in members))
    roles = db.find_by_ids("roles", (member.role_id for member in members))
    roster = []
    for member in members:
        user = users.get(member.user_id)
        role = roles.get(member.role_id)
        if not user:
            continue
        roster.append(
            {
                "id": member.id,
                "name": user.full_name,
                "email": user.email,
                "role": role.name if role else None,
            }
        )
    return roster


AI_GENERATED_TAGS = ("ai", "anthropic", "claude")


def _delete_generated_meeting_actions(db: MongoStore, workspace_id: int, meeting_id: int) -> None:
    # "anthropic" is how AI-made items were tagged before the provider-neutral layer.
    generated = {"$in": list(AI_GENERATED_TAGS)}
    db.delete_many("action_items", {"workspace_id": workspace_id, "meeting_id": meeting_id, "generated_by": generated})
    db.delete_many(
        "tasks",
        {"workspace_id": workspace_id, "linked_module": "meeting", "linked_id": meeting_id, "generated_by": generated},
    )


def _create_action_item_and_task(
    db: MongoStore,
    *,
    workspace_id: int,
    meeting_id: int,
    created_by_user_id: int | None,
    description: str,
    assigned_to_member_id: int | None,
    due_date: str | None,
    priority: str = "medium",
    generated_by: str = "manual",
    meeting_title: str = "",
):
    action_item = db.insert(
        "action_items",
        {
            "meeting_id": meeting_id,
            "workspace_id": workspace_id,
            "description": description.strip(),
            "assigned_to_member_id": assigned_to_member_id,
            "due_date": due_date,
            "status": "open",
            "generated_by": generated_by,
        },
    )
    db.insert(
        "tasks",
        {
            "workspace_id": workspace_id,
            "title": description.strip(),
            "description": f"From the meeting: {meeting_title}",
            "action_item_id": action_item.id,
            "assigned_to_member_id": assigned_to_member_id,
            "due_date": due_date,
            "priority": priority,
            "status": "todo",
            "linked_module": "meeting",
            "linked_id": meeting_id,
            "created_by_user_id": created_by_user_id,
            "generated_by": generated_by,
        },
    )
    return action_item


def _tell_new_owners(db: MongoStore, meeting, actor_user_id: int) -> None:
    """Tell people about their action items once the minutes are out, and once only."""
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if _minutes_state(minutes) != "published":
        return
    waiting = [
        item for item in db.find_many("action_items", {"meeting_id": meeting.id, "status": {"$nin": ["done", "completed", "cancelled"]}})
        if item.get("assigned_to_member_id") and item.get("told_member_id") != item.assigned_to_member_id
    ]
    if not waiting:
        return
    for item in waiting:
        db.update_one("action_items", {"id": item.id}, {"told_member_id": item.assigned_to_member_id})
        item["title"] = item.description
    tell_assignees(db, meeting.workspace_id, actor_user_id, waiting, meeting_title=meeting.title)


def _task_for(db: MongoStore, item):
    """The task made for an action item. Older ones weren't linked, so match those by their words."""
    task = db.find_one("tasks", {"workspace_id": item.workspace_id, "action_item_id": item.id})
    same = {"workspace_id": item.workspace_id, "linked_module": "meeting", "linked_id": item.meeting_id, "title": item.description}
    return task or db.find_one("tasks", {**same, "action_item_id": None})


def _without_ai(minutes, error_message: str | None = None):
    """AI didn't write anything: say so, and leave whatever was already written exactly as it was."""
    if minutes.get("published_at") and (minutes.get("summary") or minutes.get("content")):
        minutes["ai_status"] = "published"
    else:
        minutes["ai_status"] = "generation_failed" if error_message else "manual_draft"
    minutes["generation_error"] = error_message
    minutes["generation_job"] = None
    minutes["updated_at"] = datetime.utcnow()
    return minutes


def _generate_minutes_for_meeting(db: MongoStore, meeting, minutes, user_id: int | None = None, *, restart: bool = True):
    """Start drafting minutes. Quick checks happen now; the AI call runs as a background job.

    `restart=False` (the Regenerate button) leaves a job that is already running alone.
    """
    transcript = (meeting.get("transcript") or "").strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="Add the transcript first.")

    if minutes.get("ai_status") == "generating" and not restart and not is_stale(minutes.get("generation_started_at")):
        return minutes  # already being drafted; don't start (and pay for) a second run

    if not ai_configured("meeting_minutes"):
        minutes = _without_ai(minutes)
        return db.save("meeting_minutes", minutes)

    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        limited = (
            f"This transcript is too long for AI drafting ({len(transcript):,} characters; the limit is "
            f"{MAX_TRANSCRIPT_CHARS:,}). Write the minutes yourself, or upload a shorter part."
        )
    else:
        limited = ai_block_message(db, meeting.workspace_id, user_id, "meeting_minutes")
    if limited:
        minutes = _without_ai(minutes, limited)
        return db.save("meeting_minutes", minutes)

    job_id = new_job_id()
    minutes["ai_status"] = "generating"
    minutes["generation_job"] = job_id
    minutes["generation_started_at"] = datetime.utcnow()
    minutes["generation_error"] = None
    minutes["updated_at"] = datetime.utcnow()
    db.save("meeting_minutes", minutes)
    run_in_background("meeting_minutes", _draft_minutes_job, meeting.id, job_id, user_id)
    return db.find_one("meeting_minutes", {"meeting_id": meeting.id})


def _note_who_was_there(db: MongoStore, meeting, names: list[str], source: str, emails: dict[str, str] | None = None) -> None:
    """Fill in attendance from a call or transcript, unless someone has already set it by hand."""
    if meeting.get("attendance_source") == "manual":
        return
    members, others = match_people(_member_roster(db, meeting.workspace_id), names, emails)
    if members or others:
        set_present(db, meeting, members, others, source)


def _draft_minutes_job(meeting_id: int, job_id: str, user_id: int | None) -> None:
    """Runs in the background: ask the AI for minutes and store them, unless a newer job took over."""
    db = store
    meeting = db.find_by_id("meetings", meeting_id)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not meeting or not minutes or minutes.get("generation_job") != job_id:
        return
    transcript = (meeting.get("transcript") or "").strip()
    try:
        draft = generate_meeting_minutes(
            transcript=transcript,
            meeting_title=meeting.title,
            agenda=meeting.get("agenda", []),
            member_roster=[{key: person[key] for key in ("id", "name", "role")} for person in _member_roster(db, meeting.workspace_id)],
            meeting_date=when_text(meeting),
            attendance=attendance_line(db, meeting),
            present=names_present(db, meeting) if attendance_line(db, meeting) else None,
            log_usage=usage_logger(db, meeting.workspace_id, user_id),
        )
    except AIError as exc:
        minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
        if minutes and minutes.get("generation_job") == job_id:
            minutes = _without_ai(minutes, exc.public_message)
            db.save("meeting_minutes", minutes)
        return

    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not minutes or minutes.get("generation_job") != job_id:
        return  # superseded by a newer transcript while we waited

    # Action items first: the page stops polling once it sees "generated", so they must already exist.
    _delete_generated_meeting_actions(db, meeting.workspace_id, meeting.id)
    for item in draft.action_items:
        _create_action_item_and_task(
            db,
            workspace_id=meeting.workspace_id,
            meeting_id=meeting.id,
            created_by_user_id=meeting.get("created_by_user_id"),
            description=item.description,
            assigned_to_member_id=item.assigned_to_member_id,
            due_date=item.due_date,
            priority=item.priority,
            generated_by="ai",
            meeting_title=meeting.title,
        )

    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not minutes or minutes.get("generation_job") != job_id:
        return  # superseded meanwhile; the newer job replaces these action items when it finishes
    minutes["summary"] = draft.summary
    minutes["content"] = draft.content
    minutes["attendance_summary"] = draft.attendance_summary
    minutes["attendance_typed"] = False
    minutes["attendance_section"] = section_in(draft.content)
    fill_in_minutes(db, db.find_by_id("meetings", meeting_id), minutes)  # the real count, when we know who was there
    minutes["decisions"] = draft.decisions
    minutes["ai_status"] = "generated"
    minutes["generated_by_model"] = draft.model
    minutes["generated_by_provider"] = draft.provider
    minutes["generated_at"] = datetime.utcnow()
    minutes["published_at"] = minutes["published_by_user_id"] = None  # a new draft is checked again before people see it
    minutes["generation_error"] = None
    minutes["generation_job"] = None
    minutes["updated_at"] = datetime.utcnow()
    db.save("meeting_minutes", minutes)


def _expire_stale_minutes(db: MongoStore, minutes):
    """A draft left "generating" by a restart is marked failed so it can be retried."""
    if minutes and minutes.get("ai_status") == "generating" and is_stale(minutes.get("generation_started_at")):
        minutes["ai_status"] = "generation_failed"
        minutes["generation_error"] = INTERRUPTED_MESSAGE
        minutes["generation_job"] = None
        minutes = db.save("meeting_minutes", minutes)
    return minutes


@router.get("", response_model=schemas.Page[schemas.MeetingOut])
def list_meetings(
    workspace_id: int,
    when: Literal["upcoming", "past"] | None = Query(None, description="From today on, soonest first; or before today, latest first."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.view")),
):
    query: dict = {"workspace_id": workspace_id}
    sort = [("created_at", DESC), ("id", DESC)]
    if when:
        today = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")  # Lagos, like the times people type
        query["scheduled_for"] = {"$gte": today} if when == "upcoming" else {"$lt": today}
        order = ASC if when == "upcoming" else DESC
        sort = [("scheduled_for", order), ("id", order)]
    meetings = db.find_many("meetings", query, sort=sort, limit=page.limit, skip=page.offset)
    minutes = {item.meeting_id: item for item in db.find_many("meeting_minutes", {"meeting_id": {"$in": [m.id for m in meetings]}})}
    items = [_meeting_out(db, meeting, minutes.get(meeting.id)) for meeting in meetings]
    for item in items:
        item.transcript = None  # long, and only the meeting's own page shows it
    return schemas.Page(items=items, total=db.count("meetings", query), limit=page.limit, offset=page.offset)


@router.post("", response_model=schemas.MeetingOut, status_code=201)
def create_meeting(
    workspace_id: int,
    payload: schemas.MeetingCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    values = payload.model_dump(exclude=SAVE_OPTIONS)
    _clean_people(db, workspace_id, values)
    meeting = db.insert(
        "meetings",
        {
            **values,
            "workspace_id": workspace_id,
            "status": "scheduled",
            "created_by_user_id": membership.user_id,
            "transcript": None,
            "transcript_source": None,
        },
    )
    minutes = db.insert(
        "meeting_minutes",
        {
            "meeting_id": meeting.id,
            "summary": None,
            "content": None,
            "ai_status": "draft",
            "published_at": None,
            "published_by_user_id": None,
            "updated_at": datetime.utcnow(),
        },
    )
    meeting["minutes_id"] = minutes.id
    if payload.schedule_on_google:
        warning = add_to_google(
            db, meeting, membership.user_id,
            choice=payload.google_account, with_meet=payload.create_meet_link, notetaker=payload.add_fireflies_notetaker,
        )
    else:
        warning = tell_by_email(db, meeting, membership.user_id, "invite")
    db.save("meetings", meeting)
    out = _meeting_out(db, meeting)
    out.scheduling_warning = warning
    return out


@router.get("/{meeting_id}", response_model=schemas.MeetingDetailOut)
def get_meeting(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.view")),
):
    return _detail_out(db, _meeting_or_404(db, workspace_id, meeting_id), membership)


@router.patch("/{meeting_id}", response_model=schemas.MeetingOut)
def update_meeting(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.MeetingUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    if meeting.get("status") == "cancelled":
        raise HTTPException(status_code=409, detail="This meeting was cancelled, so it can't be changed. Schedule a new one.")
    values = payload.model_dump(exclude_unset=True, exclude=SAVE_OPTIONS)
    _clean_people(db, workspace_id, values)
    has_meet = meeting.get("virtual_link_provider") == "google_meet"
    if payload.create_meet_link:
        values["virtual_link"] = meeting.get("virtual_link") if has_meet else None
    elif "virtual_link" in values and values["virtual_link"] != meeting.get("virtual_link"):
        values["virtual_link_provider"] = values["google_space_name"] = None
        has_meet = False
    before = {key: meeting.get(key) for key in SHOWN_TO_GUESTS}
    invited_before = {user.id for user in invited_users(db, meeting)}
    meeting.update(values)
    warning = None
    changed = any(meeting.get(key) != before[key] for key in SHOWN_TO_GUESTS)
    if meeting.get("google_event_id"):
        if changed or (payload.create_meet_link and not has_meet):
            warning = update_on_google(db, meeting, membership.user_id, with_meet=has_meet or payload.create_meet_link)
    elif payload.schedule_on_google:
        warning = add_to_google(
            db, meeting, membership.user_id,
            choice=payload.google_account, with_meet=payload.create_meet_link, notetaker=payload.add_fireflies_notetaker,
        )
    elif changed and not is_over(meeting):
        meeting["invite_version"] = (meeting.get("invite_version") or 0) + 1
        db.save("meetings", meeting)  # the emails read it back
        invited = {user.id for user in invited_users(db, meeting)}
        warning = tell_by_email(db, meeting, membership.user_id, "invite", only=invited - invited_before)
        if invited & invited_before and any(meeting.get(key) != before[key] for key in SHOWN_TO_GUESTS[:7]):
            warning = tell_by_email(db, meeting, membership.user_id, "update", only=invited & invited_before) or warning
    meeting = db.save("meetings", meeting)
    out = _meeting_out(db, meeting)
    out.scheduling_warning = warning
    return out


@router.post("/{meeting_id}/cancel", response_model=schemas.MeetingDetailOut)
def cancel_meeting(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    """Call the meeting off and tell the people invited. It stays in the list, marked as cancelled."""
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    if meeting.get("status") == "cancelled":
        return _detail_out(db, meeting, membership)
    on_google = bool(meeting.get("google_event_id"))
    warning = cancel_on_google(db, meeting, membership.user_id) if on_google else None
    meeting["status"] = "cancelled"
    meeting["invite_version"] = (meeting.get("invite_version") or 0) + 1
    meeting = db.save("meetings", meeting)
    if not on_google and not is_over(meeting):
        warning = tell_by_email(db, meeting, membership.user_id, "cancel")
    out = _detail_out(db, meeting, membership)
    out.scheduling_warning = warning
    return out


@router.post("/{meeting_id}/transcript", response_model=schemas.MeetingDetailOut)
def upload_transcript(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.TranscriptUpload,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    if len(payload.transcript.strip()) > MAX_TRANSCRIPT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Transcripts can be up to {MAX_TRANSCRIPT_CHARS:,} characters (about five hours of talk). "
            f"This one is {len(payload.transcript.strip()):,}. Split it, or paste the part you need minuted.",
        )
    meeting["transcript"] = payload.transcript.strip()
    meeting["transcript_source"] = "manual"
    meeting["status"] = "completed"
    db.save("meetings", meeting)
    _note_who_was_there(db, meeting, speakers_in(meeting.transcript), "transcript")

    minutes = _minutes_record(db, meeting.id)
    if payload.draft:
        minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id)
    return _detail_out(db, meeting, membership, minutes)


@router.post("/{meeting_id}/transcript-file", response_model=schemas.TranscriptFileOut)
async def read_file(
    workspace_id: int,
    meeting_id: int,
    request: Request,
    kind: str = Query(max_length=8, description="The file's ending: docx, pdf, txt, md, vtt or srt."),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    """Read the words out of a file, for the person to check before saving. The file itself isn't kept."""
    _meeting_or_404(db, workspace_id, meeting_id)
    data = await request.body()
    try:
        return schemas.TranscriptFileOut(text=await run_in_threadpool(read_transcript_file, kind.lower(), data))
    except TranscriptFileError as exc:
        raise HTTPException(status_code=413 if len(data) > MAX_FILE_BYTES else 400, detail=str(exc)) from exc


@router.put("/{meeting_id}/attendance", response_model=schemas.MeetingDetailOut)
def record_attendance(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.AttendanceUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    already = set(meeting.get("present_member_ids") or [])  # someone who has since left still counts as having been there
    query = {"workspace_id": workspace_id, "id": {"$in": payload.member_ids}}
    members = [member.id for member in db.find_many("workspace_members", query) if member.status == "active" or member.id in already]
    set_present(db, meeting, sorted(members), list(dict.fromkeys(name for name in payload.others if name)), "manual")
    return _detail_out(db, meeting, membership)


@router.post("/{meeting_id}/generate-minutes", response_model=schemas.MeetingDetailOut)
def generate_minutes(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    minutes = _minutes_record(db, meeting.id)
    minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id, restart=False)
    return _detail_out(db, meeting, membership, minutes)


@router.patch("/{meeting_id}/minutes", response_model=schemas.MeetingMinutesOut)
def update_minutes(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.MeetingMinutesUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    minutes = _minutes_record(db, meeting_id)
    changes = payload.model_dump(exclude_unset=True)
    if "attendance_summary" in changes and (changes["attendance_summary"] or None) != (minutes.get("attendance_summary") or attendance_line(db, meeting)):
        minutes["attendance_typed"] = bool(changes["attendance_summary"])
    minutes.update(changes)
    minutes["generation_error"] = None  # a person has taken over from the failed draft
    minutes["updated_at"] = datetime.utcnow()
    minutes = db.save("meeting_minutes", minutes)
    return _minutes_out(minutes)


@router.post("/{meeting_id}/minutes/publish", response_model=schemas.MeetingMinutesOut)
def publish_minutes(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.publish_minutes")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if _minutes_state(minutes) == "none":
        raise HTTPException(status_code=400, detail="Write the minutes before publishing them.")
    if _minutes_state(minutes) == "drafting":
        raise HTTPException(status_code=409, detail="The draft is still being written. Try again in a minute.")
    minutes["published_at"] = datetime.utcnow()
    minutes["published_by_user_id"] = membership.user_id
    minutes["ai_status"] = "published"
    minutes["updated_at"] = datetime.utcnow()
    minutes = db.save("meeting_minutes", minutes)
    _tell_new_owners(db, meeting, membership.user_id)
    return _minutes_out(minutes)


@router.post("/{meeting_id}/action-items", response_model=schemas.ActionItemOut, status_code=201)
def create_action_item(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.ActionItemCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    require_member_id(db, workspace_id, payload.assigned_to_member_id)
    item = _create_action_item_and_task(
        db,
        workspace_id=workspace_id,
        meeting_id=meeting_id,
        created_by_user_id=membership.user_id,
        description=payload.description,
        assigned_to_member_id=payload.assigned_to_member_id,
        due_date=payload.due_date,
        generated_by="manual",
        meeting_title=meeting.title,
    )
    _tell_new_owners(db, meeting, membership.user_id)
    return _action_item_out(db, item)


def _action_item_or_404(db: MongoStore, workspace_id: int, meeting_id: int, item_id: int):
    item = db.find_one("action_items", {"id": item_id, "meeting_id": meeting_id})  # the caller's workspace, checked with its meeting
    if not item:
        raise HTTPException(status_code=404, detail="That action item is no longer there.")
    item["workspace_id"] = workspace_id  # the demo's samples were made without one
    return item


@router.patch("/{meeting_id}/action-items/{item_id}", response_model=schemas.ActionItemOut)
def update_action_item(
    workspace_id: int,
    meeting_id: int,
    item_id: int,
    payload: schemas.ActionItemUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    item = _action_item_or_404(db, workspace_id, meeting_id, item_id)
    require_member_id(db, workspace_id, payload.assigned_to_member_id, current=item.get("assigned_to_member_id"))
    task = _task_for(db, item)
    item.update(payload.model_dump(exclude_unset=True))
    item = db.save("action_items", item)
    if task:
        db.update_one("tasks", {"id": task.id}, {
            "title": item.description, "assigned_to_member_id": item.get("assigned_to_member_id"), "due_date": item.get("due_date"),
            "action_item_id": item.id,
        })
    _tell_new_owners(db, meeting, membership.user_id)
    return _action_item_out(db, item)


@router.delete("/{meeting_id}/action-items/{item_id}", response_model=schemas.AuthStatusResponse)
def remove_action_item(
    workspace_id: int,
    meeting_id: int,
    item_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    """Take an action item off the meeting, along with the task it made."""
    _meeting_or_404(db, workspace_id, meeting_id)
    item = _action_item_or_404(db, workspace_id, meeting_id, item_id)
    task = _task_for(db, item)
    if task:
        db.delete_one("tasks", {"id": task.id})
    db.delete_one("action_items", {"id": item.id})
    return schemas.AuthStatusResponse(message="Removed.")


@router.post("/{meeting_id}/google-meet", response_model=schemas.MeetingOut)
def attach_google_meet_link(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    integration = account_for(db, meeting, membership.user_id)
    if not integration:
        raise HTTPException(status_code=400, detail="Connect Google before creating a Meet link.")
    try:
        access_token = token_for(db, integration)
        meet_space = create_google_meet_space(access_token=access_token)
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meeting["virtual_link"] = meet_space.meeting_uri
    meeting["virtual_link_provider"] = "google_meet"
    meeting["google_space_name"] = meet_space.name
    meeting = db.save("meetings", meeting)
    return _meeting_out(db, meeting)


@router.post("/{meeting_id}/sync-transcript/google", response_model=schemas.MeetingDetailOut)
def sync_google_transcript(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    if not meeting.get("google_space_name"):
        raise HTTPException(status_code=400, detail="This meeting wasn't held on a Google Meet link made by Quorum.")
    integration = account_for(db, meeting, membership.user_id)
    if not integration:
        raise HTTPException(status_code=400, detail="The Google account this meeting was set up with is no longer connected.")
    try:
        access_token = token_for(db, integration)
        record = latest_conference_record_for_space(access_token=access_token, space_name=meeting.get("google_space_name"))
        if not record:
            raise HTTPException(status_code=404, detail="Google has no record of this meeting taking place yet. Try again after it ends.")
        transcript = latest_transcript_for_conference(access_token=access_token, conference_record_name=record["name"])
        if not transcript:
            raise HTTPException(status_code=404, detail="Google hasn't finished the transcript yet, or it wasn't turned on during the call.")
        docs_destination = transcript.get("docsDestination") or {}
        document_ref = docs_destination.get("document") or ""
        document_id = document_ref.split("/")[-1] if document_ref else ""
        if not document_id:
            raise HTTPException(status_code=400, detail="Google's transcript for this meeting couldn't be opened.")
        transcript_text = google_doc_text(access_token=access_token, document_id=document_id)
        try:
            joined = conference_participants(access_token=access_token, conference_record_name=record["name"])
        except GoogleIntegrationError:
            joined = []  # the transcript is still worth having; who spoke is the next best thing
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meeting["transcript"] = transcript_text
    meeting["transcript_source"] = "google_meet"
    meeting["status"] = "completed"
    meeting["google_conference_record"] = record["name"]
    db.save("meetings", meeting)
    _note_who_was_there(db, meeting, joined or speakers_in(transcript_text), "google_meet" if joined else "transcript")
    minutes = _generate_minutes_for_meeting(db, meeting, _minutes_record(db, meeting.id), membership.user_id)
    return _detail_out(db, meeting, membership, minutes)


@router.post("/{meeting_id}/sync-transcript/fireflies", response_model=schemas.MeetingDetailOut)
def import_fireflies_transcript(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.FirefliesTranscriptImportRequest,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    try:
        api_key = fireflies_api_key(db, workspace_id)
        if not api_key:
            raise HTTPException(status_code=400, detail="Connect Fireflies in Integrations first.")
        transcript = fetch_fireflies_transcript(api_key=api_key, transcript_id=payload.transcript_id)
    except FirefliesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meeting["transcript"] = transcript.transcript_text
    meeting["transcript_source"] = "fireflies"
    meeting["status"] = "completed"
    meeting["fireflies_transcript_id"] = transcript.transcript_id
    if transcript.title and not meeting.get("title"):
        meeting["title"] = transcript.title
    db.save("meetings", meeting)
    _note_who_was_there(db, meeting, transcript.attended, "fireflies", transcript.emails)
    minutes = _generate_minutes_for_meeting(db, meeting, _minutes_record(db, meeting.id), membership.user_id)
    return _detail_out(db, meeting, membership, minutes)
