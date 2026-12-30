from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from .. import schemas
from ..database import DESC, MongoStore, get_db, store
from ..jobs import INTERRUPTED_MESSAGE, is_stale, new_job_id, run_in_background
from ..pagination import PageParams, page_params
from ..rbac import require_member_id, require_workspace_permission
from ..services.ai import MAX_TRANSCRIPT_CHARS, AIError, ai_block_message, ai_configured, generate_meeting_minutes, usage_logger
from ..services.fireflies import FirefliesError, fetch_fireflies_transcript
from .integrations import fireflies_api_key
from ..services.google import (
    GoogleIntegrationError,
    access_token_for_integration,
    calendar_available,
    create_calendar_event,
    meet_space_name_for_code,
    create_google_meet_space,
    google_doc_text,
    latest_conference_record_for_space,
    latest_transcript_for_conference,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/meetings", tags=["meetings"])


def _meeting_out(db: MongoStore, meeting) -> schemas.MeetingOut:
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
        scheduling_warning=meeting.get("scheduling_warning"),
    )


FIREFLIES_NOTETAKER_EMAIL = "fred@fireflies.ai"


def _schedule_on_google(db: MongoStore, meeting, payload: schemas.MeetingCreate) -> None:
    """Create the Google Calendar event (with Meet link) for a new meeting. Never raises: on failure
    the meeting still exists and carries a scheduling_warning the UI can show."""
    integration = db.find_one("integrations", {"workspace_id": meeting.workspace_id, "provider": "google_workspace"})
    if not calendar_available(integration):
        meeting["scheduling_warning"] = "Connect (or reconnect) Google in Integrations to add meetings to Google Calendar."
        return
    try:
        start = datetime.fromisoformat(payload.scheduled_for.replace(" ", "T"))
    except ValueError:
        meeting["scheduling_warning"] = "Could not read the meeting time, so it was not added to Google Calendar."
        return

    attendees: list[str] = []
    if payload.invite_members:
        memberships = db.find_many("workspace_members", {"workspace_id": meeting.workspace_id, "status": "active"})
        users = db.find_by_ids("users", (m.user_id for m in memberships))
        organizer = (integration.get("connected_email") or "").lower()
        attendees = sorted({u.email for u in users.values() if u.get("email") and u.email.lower() != organizer})
    if payload.add_fireflies_notetaker:
        attendees.append(FIREFLIES_NOTETAKER_EMAIL)

    agenda = "\n".join(f"- {item}" for item in payload.agenda)
    description = f"Scheduled from Quorum.\n\nAgenda:\n{agenda}" if agenda else "Scheduled from Quorum."
    try:
        access_token, expires_at = access_token_for_integration(integration)
        integration["expires_at"] = expires_at
        db.save("integrations", integration)
        event = create_calendar_event(
            access_token=access_token,
            title=payload.title,
            description=description,
            start=start,
            duration_minutes=payload.duration_minutes,
            time_zone=payload.time_zone,
            attendee_emails=attendees,
        )
    except GoogleIntegrationError as exc:
        meeting["scheduling_warning"] = f"Meeting saved, but it wasn't added to Google Calendar. {exc}"
        return

    meeting["google_event_id"] = event.event_id
    meeting["google_event_link"] = event.html_link
    meeting["calendar_invites_sent"] = len(attendees)
    if event.meet_link:
        meeting["virtual_link"] = event.meet_link
        meeting["virtual_link_provider"] = "google_meet"
    if event.meeting_code:
        space_name = meet_space_name_for_code(access_token=access_token, meeting_code=event.meeting_code)
        if space_name:
            meeting["google_space_name"] = space_name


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
    roster = []
    for member in members:
        user = db.find_by_id("users", member.user_id)
        role = db.find_by_id("roles", member.role_id)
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
            "description": f"Action item from meeting #{meeting_id}",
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


def _fallback_minutes(minutes, transcript: str, error_message: str | None = None):
    summary = transcript.strip().split(".")[0][:240]
    minutes["summary"] = summary
    minutes["content"] = transcript.strip()
    minutes["attendance_summary"] = "Attendance details were not extracted automatically."
    minutes["decisions"] = []
    minutes["ai_status"] = "manual_draft" if not error_message else "generation_failed"
    minutes["generated_by_model"] = None
    minutes["generated_at"] = datetime.utcnow() if not error_message else None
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
        raise HTTPException(status_code=400, detail="Upload a transcript before generating minutes")

    if minutes.get("ai_status") == "generating" and not restart and not is_stale(minutes.get("generation_started_at")):
        return minutes  # already being drafted; don't start (and pay for) a second run

    if not ai_configured("meeting_minutes"):
        minutes = _fallback_minutes(minutes, transcript)
        return db.save("meeting_minutes", minutes)

    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        limited = (
            f"This transcript is too long for AI drafting ({len(transcript):,} characters; the limit is "
            f"{MAX_TRANSCRIPT_CHARS:,}). It's kept below as a draft you can edit."
        )
    else:
        limited = ai_block_message(db, meeting.workspace_id, user_id, "meeting_minutes")
    if limited:
        minutes = _fallback_minutes(minutes, transcript, limited)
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
            member_roster=_member_roster(db, meeting.workspace_id),
            log_usage=usage_logger(db, meeting.workspace_id, user_id),
        )
    except AIError as exc:
        minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
        if minutes and minutes.get("generation_job") == job_id:
            minutes = _fallback_minutes(minutes, transcript, exc.public_message)
            minutes["generation_job"] = None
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
        )

    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not minutes or minutes.get("generation_job") != job_id:
        return  # superseded meanwhile; the newer job replaces these action items when it finishes
    minutes["summary"] = draft.summary
    minutes["content"] = draft.content
    minutes["attendance_summary"] = draft.attendance_summary
    minutes["decisions"] = draft.decisions
    minutes["ai_status"] = "generated"
    minutes["generated_by_model"] = draft.model
    minutes["generated_by_provider"] = draft.provider
    minutes["generated_at"] = datetime.utcnow()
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
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.view")),
):
    query = {"workspace_id": workspace_id}
    meetings = db.find_many("meetings", query, sort=[("created_at", DESC), ("id", DESC)], limit=page.limit, skip=page.offset)
    return schemas.Page(
        items=[_meeting_out(db, meeting) for meeting in meetings], total=db.count("meetings", query), limit=page.limit, offset=page.offset
    )


@router.post("", response_model=schemas.MeetingOut, status_code=201)
def create_meeting(
    workspace_id: int,
    payload: schemas.MeetingCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = db.insert(
        "meetings",
        {
            "workspace_id": workspace_id,
            "meeting_type": payload.meeting_type,
            "scheduled_for": payload.scheduled_for,
            "venue": payload.venue,
            "virtual_link": payload.virtual_link,
            "agenda": payload.agenda,
            "quorum_threshold": payload.quorum_threshold,
            "status": "scheduled",
            "created_by_user_id": membership.user_id,
            "title": payload.title,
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
        _schedule_on_google(db, meeting, payload)
    # The warning is for this response only; don't keep it on the stored meeting.
    warning = meeting.pop("scheduling_warning", None)
    db.save("meetings", meeting)
    out = _meeting_out(db, meeting)
    out.scheduling_warning = warning
    return out


@router.get("/{meeting_id}", response_model=schemas.MeetingDetailOut)
def get_meeting(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.view")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    minutes = _expire_stale_minutes(db, db.find_one("meeting_minutes", {"meeting_id": meeting.id}))
    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)])
    return schemas.MeetingDetailOut(
        **_meeting_out(db, meeting).model_dump(),
        minutes=_minutes_out(minutes) if minutes else None,
        action_items=[_action_item_out(db, item) for item in action_items],
    )


@router.patch("/{meeting_id}", response_model=schemas.MeetingOut)
def update_meeting(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.MeetingUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    meeting.update(payload.model_dump(exclude_unset=True))
    meeting = db.save("meetings", meeting)
    return _meeting_out(db, meeting)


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

    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if minutes:
        minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id)
    else:
        minutes = None

    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)])
    return schemas.MeetingDetailOut(
        **_meeting_out(db, meeting).model_dump(),
        minutes=_minutes_out(minutes) if minutes else None,
        action_items=[_action_item_out(db, item) for item in action_items],
    )


@router.post("/{meeting_id}/generate-minutes", response_model=schemas.MeetingDetailOut)
def generate_minutes(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if not minutes:
        raise HTTPException(status_code=404, detail="Meeting minutes not found")
    minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id, restart=False)
    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)])
    return schemas.MeetingDetailOut(
        **_meeting_out(db, meeting).model_dump(),
        minutes=_minutes_out(minutes),
        action_items=[_action_item_out(db, item) for item in action_items],
    )


@router.patch("/{meeting_id}/minutes", response_model=schemas.MeetingMinutesOut)
def update_minutes(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.MeetingMinutesUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    _meeting_or_404(db, workspace_id, meeting_id)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not minutes:
        raise HTTPException(status_code=404, detail="Meeting minutes not found")
    minutes.update(payload.model_dump(exclude_unset=True))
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
    _meeting_or_404(db, workspace_id, meeting_id)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting_id})
    if not minutes:
        raise HTTPException(status_code=404, detail="Meeting minutes not found")
    minutes["published_at"] = datetime.utcnow()
    minutes["published_by_user_id"] = membership.user_id
    minutes["ai_status"] = "published"
    minutes["updated_at"] = datetime.utcnow()
    minutes = db.save("meeting_minutes", minutes)
    return _minutes_out(minutes)


@router.post("/{meeting_id}/action-items", response_model=schemas.ActionItemOut, status_code=201)
def create_action_item(
    workspace_id: int,
    meeting_id: int,
    payload: schemas.ActionItemCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.manage")),
):
    _meeting_or_404(db, workspace_id, meeting_id)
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
    )
    return _action_item_out(db, item)


@router.post("/{meeting_id}/google-meet", response_model=schemas.MeetingOut)
def attach_google_meet_link(
    workspace_id: int,
    meeting_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    meeting = _meeting_or_404(db, workspace_id, meeting_id)
    integration = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    if not integration or integration.get("status") != "connected":
        raise HTTPException(status_code=400, detail="Connect Google Workspace before creating a Meet link.")
    try:
        access_token, expires_at = access_token_for_integration(integration)
        integration["expires_at"] = expires_at
        db.save("integrations", integration)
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
        raise HTTPException(status_code=400, detail="This meeting does not have a linked Google Meet space.")
    integration = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    if not integration or integration.get("status") != "connected":
        raise HTTPException(status_code=400, detail="Connect Google Workspace before syncing transcripts.")
    try:
        access_token, expires_at = access_token_for_integration(integration)
        integration["expires_at"] = expires_at
        db.save("integrations", integration)
        record = latest_conference_record_for_space(access_token=access_token, space_name=meeting.get("google_space_name"))
        if not record:
            raise HTTPException(status_code=404, detail="No Google Meet conference record found yet for this meeting.")
        transcript = latest_transcript_for_conference(access_token=access_token, conference_record_name=record["name"])
        if not transcript:
            raise HTTPException(status_code=404, detail="No Google Meet transcript is available yet.")
        docs_destination = transcript.get("docsDestination") or {}
        document_ref = docs_destination.get("document") or ""
        document_id = document_ref.split("/")[-1] if document_ref else ""
        if not document_id:
            raise HTTPException(status_code=400, detail="Google transcript document reference was not available.")
        transcript_text = google_doc_text(access_token=access_token, document_id=document_id)
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meeting["transcript"] = transcript_text
    meeting["transcript_source"] = "google_meet"
    meeting["status"] = "completed"
    meeting["google_conference_record"] = record["name"]
    db.save("meetings", meeting)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if minutes:
        minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id)
    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)])
    return schemas.MeetingDetailOut(
        **_meeting_out(db, meeting).model_dump(),
        minutes=_minutes_out(minutes) if minutes else None,
        action_items=[_action_item_out(db, item) for item in action_items],
    )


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
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if minutes:
        minutes = _generate_minutes_for_meeting(db, meeting, minutes, membership.user_id)
    action_items = db.find_many("action_items", {"meeting_id": meeting.id}, sort=[("created_at", DESC)])
    return schemas.MeetingDetailOut(
        **_meeting_out(db, meeting).model_dump(),
        minutes=_minutes_out(minutes) if minutes else None,
        action_items=[_action_item_out(db, item) for item in action_items],
    )
