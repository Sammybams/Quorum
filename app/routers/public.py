from datetime import datetime, timedelta
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..rate_limit import RateLimited, client_ip, enforce, hit
from .. import schemas
from ..addresses import TAKEN, find_workspace, suggest
from ..database import DESC, MongoStore, get_db
from ..payments import payment_callback_url
from ..new_workspace import readable_description
from ..payouts import CheckoutFailed, open_checkout
from ..utils.urls import campaign_path, event_path, validate_public_slug
from ..verification import CHECKS, is_verified
from .campaigns import _contribution_out, _stream_out

router = APIRouter(prefix="/public", tags=["public"])


def _referer_platform(referer: str | None) -> str:
    if not referer or referer == "direct":
        return "direct"
    host = urlparse(referer).netloc.lower()
    if "instagram" in host:
        return "instagram"
    if "facebook" in host or "fb." in host:
        return "facebook"
    if "twitter" in host or "x.com" in host:
        return "x"
    if "linkedin" in host:
        return "linkedin"
    if "whatsapp" in host:
        return "whatsapp"
    return host or "unknown"


def _is_expired(short_link) -> bool:
    expires_at = short_link.get("expires_at")
    if not expires_at:
        return False
    if isinstance(expires_at, str):
        try:
            expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            return False
    if getattr(expires_at, "tzinfo", None):
        expires_at = expires_at.replace(tzinfo=None)
    return expires_at < datetime.utcnow()


def _workspace_or_404(db: MongoStore, workspace_slug: str):
    workspace = find_workspace(db, workspace_slug)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


def _scoped_event_or_404(db: MongoStore, workspace_slug: str, event_slug: str):
    workspace = _workspace_or_404(db, workspace_slug)
    event = db.find_one("events", {"workspace_id": workspace.id, "slug": event_slug})
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return workspace, event


def _legacy_event_or_404(db: MongoStore, event_slug: str):
    # Old /e/{slug} URLs: slugs used to be platform-unique, so the oldest match is the original owner.
    matches = db.find_many("events", {"slug": event_slug}, sort=[("created_at", 1)], limit=1)
    if not matches:
        raise HTTPException(status_code=404, detail="Event not found")
    event = matches[0]
    return db.find_by_id("workspaces", event.workspace_id), event


def _event_public_out(workspace, event) -> dict:
    return {
        "title": event.title,
        "slug": event.slug,
        "event_type": event.event_type,
        "starts_at": event.starts_at,
        "venue": event.get("venue"),
        "location_url": event.get("location_url"),
        "description": event.get("description"),
        "rsvp_enabled": event.get("rsvp_enabled", True),
        "rsvp_count": event.get("rsvp_count", 0),
        "thumbnail_url": event.get("thumbnail_url"),
        "workspace_name": workspace.name if workspace else "Quorum",
        "workspace_slug": workspace.slug if workspace else "",
        "path": event_path(workspace.slug, event.slug) if workspace else None,
        "verified": is_verified(workspace),
    }


def _rsvp(db: MongoStore, event, payload: schemas.EventAttendeeCreate) -> schemas.EventAttendeeOut:
    if not event.get("rsvp_enabled", True):
        raise HTTPException(status_code=400, detail="RSVP is disabled for this event")

    attendee = db.find_one("event_attendees", {"event_id": event.id, "email": payload.email.strip().lower()})
    if attendee is None:
        attendee = db.insert(
            "event_attendees",
            {
                "event_id": event.id,
                "workspace_id": event.workspace_id,
                # No member_id for guests (the field is left out, not null).
                "full_name": payload.full_name.strip(),
                "email": payload.email.strip().lower(),
                "status": "registered",
                "rsvp_at": datetime.utcnow(),
                "checked_in_at": None,
            },
        )
        db.increment("events", {"id": event.id}, "rsvp_count", 1)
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


@router.get("/events/{event_id}/cover")
def event_cover(event_id: int, db: MongoStore = Depends(get_db)):
    cover = db.find_one("event_covers", {"event_id": event_id})
    if not cover:
        raise HTTPException(status_code=404, detail="Cover not found")
    return Response(
        content=bytes(cover["data"]),
        media_type=cover.get("content_type", "image/jpeg"),
        # URLs carry ?v=<upload time>, so a cached copy never goes stale.
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/w/{workspace_slug}/e/{event_slug}")
def get_workspace_event(workspace_slug: str, event_slug: str, db: MongoStore = Depends(get_db)):
    workspace, event = _scoped_event_or_404(db, workspace_slug, event_slug)
    return _event_public_out(workspace, event)


@router.post("/w/{workspace_slug}/e/{event_slug}/rsvp", response_model=schemas.EventAttendeeOut, status_code=201)
def workspace_event_rsvp(request: Request, workspace_slug: str, event_slug: str, payload: schemas.EventAttendeeCreate, db: MongoStore = Depends(get_db)):
    enforce(request, "rsvp", limit=100, window=3600, message="Too many registrations from this network. Try again later.")
    _workspace, event = _scoped_event_or_404(db, workspace_slug, event_slug)
    return _rsvp(db, event, payload)


@router.get("/e/{event_slug}")
def get_public_event(event_slug: str, db: MongoStore = Depends(get_db)):
    """Legacy (pre-workspace-scoped) lookup, kept so old shared links still resolve."""
    workspace, event = _legacy_event_or_404(db, event_slug)
    return _event_public_out(workspace, event)


@router.post("/e/{event_slug}/rsvp", response_model=schemas.EventAttendeeOut, status_code=201)
def public_event_rsvp(request: Request, event_slug: str, payload: schemas.EventAttendeeCreate, db: MongoStore = Depends(get_db)):
    enforce(request, "rsvp", limit=100, window=3600, message="Too many registrations from this network. Try again later.")
    _workspace, event = _legacy_event_or_404(db, event_slug)
    return _rsvp(db, event, payload)


def _scoped_campaign_or_404(db: MongoStore, workspace_slug: str, campaign_slug: str):
    workspace = _workspace_or_404(db, workspace_slug)
    campaign = db.find_one("campaigns", {"workspace_id": workspace.id, "slug": campaign_slug})
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return workspace, campaign


def _legacy_campaign_or_404(db: MongoStore, campaign_slug: str):
    matches = db.find_many("campaigns", {"slug": campaign_slug}, sort=[("created_at", 1)], limit=1)
    if not matches:
        raise HTTPException(status_code=404, detail="Campaign not found")
    campaign = matches[0]
    return db.find_by_id("workspaces", campaign.workspace_id), campaign


def _campaign_public_out(db: MongoStore, workspace, campaign) -> dict:
    streams = db.find_many("funding_streams", {"campaign_id": campaign.id})
    contributions = db.find_many("contributions", {"campaign_id": campaign.id, "status": "confirmed"})
    confirmed_contributors = {
        contribution.get("contributor_email") or contribution.get("contributor_name") or str(contribution.id)
        for contribution in contributions
    }
    return {
        "name": campaign.name,
        "slug": campaign.slug,
        "target_amount": campaign.target_amount,
        "raised_amount": campaign.get("raised_amount", 0),
        "status": campaign.status,
        "progress_pct": min(100, round((campaign.get("raised_amount", 0) / campaign.target_amount) * 100)) if campaign.target_amount else 0,
        "workspace_name": workspace.name,
        "workspace_slug": workspace.slug,
        "workspace": {"name": workspace.name, "slug": workspace.slug},
        "verified": is_verified(workspace),
        "path": campaign_path(workspace.slug, campaign.slug),
        "funding_streams": [_stream_out(db, stream).model_dump() for stream in streams],
        "contributor_count": len(confirmed_contributors),
    }


def _submit_contribution(db: MongoStore, workspace, campaign, payload: schemas.PublicContributionCreate) -> schemas.PublicContributionResponse:
    if campaign.status != "active":
        raise HTTPException(status_code=400, detail="Campaign is not accepting contributions")

    if payload.stream_id:
        stream = db.find_one(
            "funding_streams",
            {"id": payload.stream_id, "campaign_id": campaign.id, "workspace_id": campaign.workspace_id},
        )
        if not stream:
            raise HTTPException(status_code=404, detail="Funding stream not found")

    reference = f"QRM-CAMP-{uuid4().hex[:14].upper()}"
    checkout = None
    if payload.contributor_email:
        try:
            checkout = open_checkout(
                db,
                campaign.workspace_id,
                email=payload.contributor_email,
                amount=payload.amount,
                reference=reference,
                callback_url=payment_callback_url(campaign_path(workspace.slug, campaign.slug)),
                metadata={
                    "type": "campaign_contribution",
                    "campaign_id": campaign.id,
                    "campaign_slug": campaign.slug,
                    "workspace_id": campaign.workspace_id,
                    "stream_id": payload.stream_id,
                },
            )
        except CheckoutFailed as exc:
            raise HTTPException(status_code=502, detail="Online payment isn't available right now. Try again in a few minutes.") from exc

    contribution = db.insert(
        "contributions",
        {
            "workspace_id": campaign.workspace_id,
            "campaign_id": campaign.id,
            "stream_id": payload.stream_id,
            "contributor_name": payload.contributor_name,
            "contributor_email": payload.contributor_email,
            "amount": payload.amount,
            "method": "paystack" if checkout else "public",
            "gateway_ref": reference,
            "receipt_url": None,
            "is_anonymous": payload.is_anonymous,
            "status": "pending",
            "confirmed_by_user_id": None,
            "confirmed_at": None,
        },
    )

    return schemas.PublicContributionResponse(
        contribution=_contribution_out(db, contribution),
        payment_reference=reference,
        checkout_url=checkout.authorization_url if checkout else None,
        access_code=checkout.access_code if checkout else None,
    )


@router.get("/w/{workspace_slug}/donate/{campaign_slug}")
def get_workspace_campaign(workspace_slug: str, campaign_slug: str, db: MongoStore = Depends(get_db)):
    workspace, campaign = _scoped_campaign_or_404(db, workspace_slug, campaign_slug)
    return _campaign_public_out(db, workspace, campaign)


@router.post("/w/{workspace_slug}/donate/{campaign_slug}/submissions", response_model=schemas.PublicContributionResponse)
def submit_workspace_contribution(request: Request, 
    workspace_slug: str,
    campaign_slug: str,
    payload: schemas.PublicContributionCreate,
    db: MongoStore = Depends(get_db),
):
    enforce(request, "donation", limit=30, window=3600, message="Too many submissions from this network. Try again later.")
    workspace, campaign = _scoped_campaign_or_404(db, workspace_slug, campaign_slug)
    return _submit_contribution(db, workspace, campaign, payload)


@router.get("/donate/{campaign_slug}")
def get_public_campaign(campaign_slug: str, db: MongoStore = Depends(get_db)):
    """Legacy (pre-workspace-scoped) lookup, kept so old shared links still resolve."""
    workspace, campaign = _legacy_campaign_or_404(db, campaign_slug)
    return _campaign_public_out(db, workspace, campaign)


@router.post("/donate/{campaign_slug}/submissions", response_model=schemas.PublicContributionResponse)
def submit_public_contribution(request: Request, campaign_slug: str, payload: schemas.PublicContributionCreate, db: MongoStore = Depends(get_db)):
    enforce(request, "donation", limit=30, window=3600, message="Too many submissions from this network. Try again later.")
    workspace, campaign = _legacy_campaign_or_404(db, campaign_slug)
    return _submit_contribution(db, workspace, campaign, payload)


@router.get("/address", response_model=schemas.AddressCheck)
def check_address(request: Request, value: str, workspace_id: int | None = None, db: MongoStore = Depends(get_db)):
    """Whether a web address is free, asked while someone types one. An association's own old ones are free to it."""
    enforce(request, "check-address", limit=600, window=3600)
    try:
        slug = validate_public_slug(value[:120], kind="web")
    except HTTPException as exc:
        return schemas.AddressCheck(address=value[:120], free=False, problem=exc.detail)
    holder = find_workspace(db, slug)
    if holder is None or holder.id == workspace_id:
        return schemas.AddressCheck(address=slug, free=True)
    return schemas.AddressCheck(address=slug, free=False, problem=TAKEN, suggestion=suggest(db, slug))


@router.get("/verified/{workspace_slug}", response_model=schemas.PublicVerificationOut)
def why_verified(workspace_slug: str, db: MongoStore = Depends(get_db)):
    """For people who tap the badge. What the reviewer found, and the files they saw, stay with the Quorum team."""
    workspace = find_workspace(db, workspace_slug)
    if not is_verified(workspace):
        raise HTTPException(status_code=404, detail="This association isn't verified.")
    record = workspace.verification
    return schemas.PublicVerificationOut(
        name=workspace.name, slug=workspace.slug, school=record.get("school"), checked_on=record["reviewed_at"],
        checks=[schemas.PublicCheckOut(title=CHECKS[kind][0], text=CHECKS[kind][1]) for kind in record.get("checks") or [] if kind in CHECKS],
        note=record.get("public_note"),
    )


@router.get("/portal/{workspace_slug}")
def get_public_portal(workspace_slug: str, db: MongoStore = Depends(get_db)):
    workspace = find_workspace(db, workspace_slug)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")

    links = db.find_many("short_links", {"workspace_id": workspace.id, "is_active": True}, sort=[("created_at", DESC)])
    # Event times are wall-clock strings in WAT ("YYYY-MM-DD HH:MM"), which sort as text.
    today = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")
    events = db.find_many("events", {"workspace_id": workspace.id, "starts_at": {"$gte": today}}, sort=[("starts_at", 1)], limit=5)
    announcements = db.find_many(
        "announcements",
        # Anyone can open the portal, so only show what was meant for everyone.
        {"workspace_id": workspace.id, "status": "published", "audience": {"$in": ["all_members", None]}},
        sort=[("is_pinned", DESC), ("published_at", DESC)],
        limit=5,
    )

    return {
        "workspace": {
            "name": workspace.name,
            "slug": workspace.slug,
            "description": readable_description(workspace.get("description")),
            "verified": is_verified(workspace),
        },
        "links": [
            {
                "id": item.id,
                "slug": item.slug,
                "title": item.get("title"),
                "destination_url": item.destination_url,
                "click_count": item.get("click_count", 0),
                "expires_at": item.get("expires_at"),
            }
            for item in links
            if not _is_expired(item)
        ],
        "events": [
            {
                "title": item.title,
                "slug": item.slug,
                "starts_at": item.starts_at,
                "venue": item.get("venue"),
                "thumbnail_url": item.get("thumbnail_url"),
            }
            for item in events
        ],
        "announcements": [
            {"title": item.title, "body": item.body, "is_pinned": item.get("is_pinned", False), "published_at": item.get("published_at")}
            for item in announcements
        ],
    }


@router.get("/resolve/{slug}")
def resolve_public_short_link(slug: str, db: MongoStore = Depends(get_db)):
    short_link = db.find_one("short_links", {"slug": slug, "is_active": True})
    if not short_link:
        raise HTTPException(status_code=404, detail="Short link not found")
    if _is_expired(short_link):
        raise HTTPException(status_code=410, detail="Short link has expired")
    return {
        "link_id": short_link.id,
        "slug": short_link.slug,
        "destination": short_link.destination_url,
        "destination_url": short_link.destination_url,
    }


def _first_click(request: Request, link_id: int) -> bool:
    """Count one click per visitor per link every 10 minutes."""
    try:
        hit("link-click", f"{link_id}:{client_ip(request)}", limit=1, window=600)
    except RateLimited:
        return False
    return True


@router.post("/click")
def log_short_link_click(request: Request, payload: schemas.ClickRequest, db: MongoStore = Depends(get_db)):
    short_link = db.find_one("short_links", {"id": payload.link_id, "is_active": True})
    if not short_link:
        raise HTTPException(status_code=404, detail="Short link not found")
    if _is_expired(short_link):
        raise HTTPException(status_code=410, detail="Short link has expired")

    if not _first_click(request, short_link.id):
        # Same visitor again within 10 minutes: don't inflate the count.
        return {"ok": True, "click_count": short_link.get("click_count", 0)}
    db.insert(
        "link_clicks",
        {
            "link_id": short_link.id,
            "workspace_id": short_link.workspace_id,
            "slug": short_link.slug,
            "referer": payload.referer or "direct",
            "platform": _referer_platform(payload.referer),
            "user_agent": payload.user_agent,
            "clicked_at": datetime.utcnow(),
        },
    )
    updated = db.increment("short_links", {"id": short_link.id}, "click_count", 1)
    return {"ok": True, "click_count": updated.get("click_count", 0) if updated else short_link.get("click_count", 0) + 1}


@router.get("/r/{slug}")
def resolve_short_link(request: Request, slug: str, db: MongoStore = Depends(get_db)):
    short_link = db.find_one("short_links", {"slug": slug, "is_active": True})
    if not short_link:
        raise HTTPException(status_code=404, detail="Short link not found")
    if _is_expired(short_link):
        raise HTTPException(status_code=410, detail="Short link has expired")
    if _first_click(request, short_link.id):
        db.increment("short_links", {"id": short_link.id}, "click_count", 1)
        short_link["click_count"] = short_link.get("click_count", 0) + 1
    return {"destination_url": short_link.destination_url, "click_count": short_link.click_count}
