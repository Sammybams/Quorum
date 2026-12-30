from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Query

from ..rate_limit import RateLimited, enforce, hit, limit_password_tries
from .. import models, schemas, two_step
from ..database import MongoStore, get_db, store
from ..pagination import PageParams, page_params, paged
from ..email import email_configured, send_invitation_email
from ..membership import restore_membership
from ..jobs import is_stale, run_in_background
from ..rbac import can_grant, require_can_grant, require_workspace_permission
from ..security import hash_password, verify_password
from ..utils.validate import check_new_password
from ..services.google import GoogleIntegrationError, access_token_for_integration, gmail_send_available, send_gmail_invitation
from .auth import _auth_response

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["invitations"])
public_router = APIRouter(tags=["invitations"])


@router.post("/invitations", response_model=schemas.InvitationOut, status_code=201)
def create_invitation(request: Request, 
    workspace_id: int,
    payload: schemas.InvitationCreate,
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    enforce(request, "invite-email", limit=60, window=3600, key=str(workspace_id),
            message="That's a lot of invitations in one hour. Try again later.")
    role = db.find_one("roles", {"workspace_id": workspace_id, "id": payload.role_id})
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    require_can_grant(membership, role)
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    inviter = db.find_by_id("users", membership.user_id)
    _limit_unverified_sender(db, workspace_id, inviter)
    two_step.confirm_grant(request, db, membership.user_id, payload.code, role)

    invitation = db.insert(
        "invitations",
        {
            "workspace_id": workspace_id,
            "email": payload.email.strip().lower(),
            "role_id": role.id,
            "invited_by_user_id": membership.user_id,
            "token": secrets.token_urlsafe(32),
            "note": payload.note,
            "status": "pending",
            "email_delivery_status": "sending",
            "email_delivery_provider": None,
            "email_delivery_sender": None,
            "email_sending_started_at": datetime.utcnow(),
            "expires_at": datetime.utcnow() + timedelta(hours=72),
        },
    )
    out = _invitation_out(db, invitation, membership, just_made=True)
    # Sending can take seconds (Gmail, then SMTP as a fallback), so it happens after we reply.
    # The Members page polls GET /invitations/{id} until the status is no longer "sending".
    run_in_background("invitation_email", _deliver_invitation_job, invitation.id, inviter.id if inviter else None)
    return out


def _limit_unverified_sender(db: MongoStore, workspace_id: int, inviter) -> None:
    """Throwaway accounts could use Quorum to email strangers, so they get a few invitations until their own email is proven."""
    if not email_configured() or (inviter and inviter.get("email_verified")):
        return
    if gmail_send_available(db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})):
        return  # sent from their own Gmail
    try:
        hit("invite-unverified", str(inviter.id if inviter else workspace_id), 5, 86_400)
    except RateLimited as exc:
        raise HTTPException(status_code=403, detail="Verify your email to send more invitations. Check your inbox for the link.") from exc


@router.get("/invitations/{invitation_id}", response_model=schemas.InvitationOut)
def get_invitation(
    workspace_id: int,
    invitation_id: int,
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    invitation = db.find_one("invitations", {"id": invitation_id, "workspace_id": workspace_id})
    if not invitation:
        raise HTTPException(status_code=404, detail="Invitation not found")
    return _invitation_out(db, invitation, membership)


def _deliver_invitation_job(invitation_id: int, inviter_id: int | None) -> None:
    """Runs in the background: email the invitation and record whether it went."""
    db = store
    invitation = db.find_by_id("invitations", invitation_id)
    if not invitation:
        return
    workspace = db.find_by_id("workspaces", invitation.workspace_id)
    role = db.find_by_id("roles", invitation.role_id)
    inviter = db.find_by_id("users", inviter_id) if inviter_id else None
    try:
        if not workspace or not role:
            raise RuntimeError("The workspace or role for this invitation no longer exists.")
        email_result = _send_workspace_invitation_email(
            db, workspace=workspace, inviter=inviter, role=role, invitation=invitation,
        )
        status, provider, sender, error = email_result.status, email_result.provider, email_result.sender, email_result.error
    except Exception as exc:  # anything unexpected still ends as "failed", never stuck on "sending"
        status, provider, sender, error = "failed", None, None, str(exc)
    delivery = {"email_delivery_status": status, "email_delivery_provider": provider, "email_delivery_sender": sender}
    if error:
        delivery["email_delivery_error"] = error[:500]
    # Only these fields: the invitation may have been accepted or cancelled while the email was going out.
    db.update_one("invitations", {"id": invitation.id}, delivery)


@router.get("/invitations", response_model=schemas.Page[schemas.InvitationOut])
def list_invitations(
    workspace_id: int,
    status: str | None = Query(None, max_length=20, description="Only invitations with this status, e.g. pending."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    query: dict = {"workspace_id": workspace_id}
    if status:
        query["status"] = status
    return paged(
        db, "invitations", query, [("created_at", -1)], page,
        out=lambda rows: [_invitation_out(db, invitation, membership) for invitation in rows],
    )


@router.post("/invite-links", response_model=schemas.InviteLinkOut, status_code=201)
def create_invite_link(
    request: Request,
    workspace_id: int,
    payload: schemas.InviteLinkCreate,
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    role = db.find_one("roles", {"workspace_id": workspace_id, "id": payload.role_id})
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    require_can_grant(membership, role)
    two_step.confirm_grant(request, db, membership.user_id, payload.code, role)
    # Links get forwarded, so they always stop working; sooner when the role can change things.
    latest = datetime.utcnow() + timedelta(days=30 if role.key == "core_member" else 7)
    expires_at = payload.expires_at.astimezone(timezone.utc).replace(tzinfo=None) if payload.expires_at else latest

    link = db.insert(
        "invite_links",
        {
            "workspace_id": workspace_id,
            "role_id": role.id,
            "token": secrets.token_urlsafe(32),
            "is_active": True,
            "expires_at": min(expires_at, latest),
        },
    )
    return _invite_link_out(db, link, membership, just_made=True)


@router.get("/invite-links", response_model=list[schemas.InviteLinkOut])
def list_invite_links(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    links = db.find_many("invite_links", {"workspace_id": workspace_id}, sort=[("created_at", -1)])
    return [_invite_link_out(db, link, membership) for link in links]


@router.delete("/invite-links/{link_id}", response_model=schemas.InviteLinkOut)
def turn_off_invite_link(
    workspace_id: int,
    link_id: int,
    db: MongoStore = Depends(get_db),
    membership: models.WorkspaceMember = Depends(require_workspace_permission("members.invite")),
):
    # Allowed for a stronger role's link too: it only takes access away, and a leaked link should be quick to stop.
    link = db.find_one("invite_links", {"id": link_id, "workspace_id": workspace_id})
    if not link:
        raise HTTPException(status_code=404, detail="Invite link not found")
    link["is_active"] = False
    return _invite_link_out(db, db.save("invite_links", link), membership)


@public_router.get("/invites/{token}", response_model=schemas.InvitePreview)
def preview_invitation(token: str, db: MongoStore = Depends(get_db)):
    invitation = db.find_one("invitations", {"token": token})
    if not invitation or invitation.status != "pending" or _is_expired(invitation.get("expires_at")):
        raise HTTPException(status_code=404, detail="Invitation not found or expired")

    workspace = db.find_by_id("workspaces", invitation.workspace_id)
    role = db.find_by_id("roles", invitation.role_id)
    if not workspace or not role:
        raise HTTPException(status_code=404, detail="Invitation not found")

    return schemas.InvitePreview(
        workspace_name=workspace.name,
        workspace_slug=workspace.slug,
        email=invitation.email,
        role_name=role.name,
        expires_at=invitation.expires_at,
    )


@public_router.post("/invites/{token}/accept", response_model=schemas.AuthLoginResponse | schemas.CodeNeeded)
def accept_invitation(request: Request, token: str, payload: schemas.InvitationAccept, db: MongoStore = Depends(get_db)):
    enforce(request, "invite-accept", limit=20, window=3600)
    invitation = db.find_one("invitations", {"token": token})
    if not invitation or invitation.status != "pending" or _is_expired(invitation.get("expires_at")):
        raise HTTPException(status_code=404, detail="Invitation not found or expired")

    workspace = db.find_by_id("workspaces", invitation.workspace_id)
    role = db.find_by_id("roles", invitation.role_id)
    if not workspace or not role:
        raise HTTPException(status_code=404, detail="Invitation not found")

    limit_password_tries(request, invitation.email.strip().lower())
    user = _resolve_accepting_user(db, invitation.email, payload, claim_workspace_id=workspace.id, claim_role=role)
    if two_step.needs_code(request, db, user, payload.code):
        return schemas.CodeNeeded()
    membership = _ensure_membership(db, workspace, user, role)
    invitation["status"] = "accepted"
    invitation["accepted_at"] = datetime.utcnow()
    db.save("invitations", invitation)
    return _auth_response(db, workspace, membership)


@public_router.get("/join/{token}", response_model=schemas.InvitePreview)
def preview_invite_link(token: str, db: MongoStore = Depends(get_db)):
    link = db.find_one("invite_links", {"token": token, "is_active": True})
    if not link or _is_expired(link.get("expires_at")):
        raise HTTPException(status_code=404, detail="Invite link not found or expired")

    workspace = db.find_by_id("workspaces", link.workspace_id)
    role = db.find_by_id("roles", link.role_id)
    if not workspace or not role:
        raise HTTPException(status_code=404, detail="Invite link not found")

    return schemas.InvitePreview(
        workspace_name=workspace.name,
        workspace_slug=workspace.slug,
        role_name=role.name,
        expires_at=link.expires_at,
    )


@public_router.post("/join/{token}/accept", response_model=schemas.AuthLoginResponse | schemas.CodeNeeded)
def accept_invite_link(request: Request, token: str, payload: schemas.InviteLinkAccept, db: MongoStore = Depends(get_db)):
    enforce(request, "invite-accept", limit=20, window=3600)
    link = db.find_one("invite_links", {"token": token, "is_active": True})
    if not link or _is_expired(link.get("expires_at")):
        raise HTTPException(status_code=404, detail="Invite link not found or expired")

    workspace = db.find_by_id("workspaces", link.workspace_id)
    role = db.find_by_id("roles", link.role_id)
    if not workspace or not role:
        raise HTTPException(status_code=404, detail="Invite link not found")

    limit_password_tries(request, payload.email.strip().lower())
    user = _resolve_accepting_user(db, payload.email.strip().lower(), payload)
    if two_step.needs_code(request, db, user, payload.code):
        return schemas.CodeNeeded()
    if db.find_one("workspace_members", {"workspace_id": workspace.id, "user_id": user.id, "status": "removed"}):
        # They may have kept the link. Coming back takes an invitation meant for them.
        raise HTTPException(status_code=403, detail="You were removed from this workspace. Ask an officer to send an invitation to your email.")
    membership = _ensure_membership(db, workspace, user, role)
    return _auth_response(db, workspace, membership)


def _token_for(db: MongoStore, viewer: models.WorkspaceMember, role: models.Role | None, token: str, just_made: bool) -> str | None:
    """Whoever holds the token can take the role, so only show it to someone who could give that role.

    When making the invitation takes a fresh code, show the token once: an open session mustn't pick it up later.
    """
    if not role or not can_grant(viewer, role):
        return None
    once = two_step.is_sensitive(role) and two_step.asks_for_code(db, viewer.user_id)
    return token if just_made or not once else None


def _invitation_out(db: MongoStore, invitation: models.Invitation, viewer: models.WorkspaceMember, *, just_made: bool = False) -> schemas.InvitationOut:
    role = db.find_by_id("roles", invitation.role_id)
    return schemas.InvitationOut(
        id=invitation.id,
        workspace_id=invitation.workspace_id,
        email=invitation.email,
        role_id=invitation.role_id,
        role_name=role.name if role else "Unknown role",
        token=_token_for(db, viewer, role, invitation.token, just_made),
        status=invitation.status,
        email_delivery_status=_delivery_status(invitation),
        email_delivery_provider=invitation.get("email_delivery_provider"),
        email_delivery_sender=invitation.get("email_delivery_sender"),
        expires_at=invitation.get("expires_at"),
        created_at=invitation.created_at,
    )


def _invite_link_out(db: MongoStore, link: models.InviteLink, viewer: models.WorkspaceMember, *, just_made: bool = False) -> schemas.InviteLinkOut:
    role = db.find_by_id("roles", link.role_id)
    return schemas.InviteLinkOut(
        id=link.id,
        workspace_id=link.workspace_id,
        role_id=link.role_id,
        role_name=role.name if role else "Unknown role",
        token=_token_for(db, viewer, role, link.token, just_made),
        is_active=link.is_active,
        expires_at=link.get("expires_at"),
        created_at=link.created_at,
    )


def _resolve_accepting_user(
    db: MongoStore,
    email: str,
    payload: schemas.InvitationAccept,
    claim_workspace_id: int | None = None,
    claim_role: models.Role | None = None,
) -> models.User:
    """Create the account for a new email, or sign in an existing one.

    An invite token (or a shared invite link) does not prove control of an existing account,
    so an existing user must confirm their current password; it is never overwritten here.

    Exception (emailed invitations only, via claim_workspace_id): an account that has no password
    yet and belongs to no other workspace may set its first password. That is the normal path for
    members an admin imported before inviting them, and grants nothing outside this workspace.
    Officers can see the invitation's link, so this is refused when the account already has a stronger
    role than the one being offered: otherwise a secretary could take over an imported president.
    """
    user = db.find_one("users", {"email": email})
    if user is None:
        _require_strong(payload.password)
        return db.insert(
            "users",
            {
                "full_name": payload.full_name.strip(),
                "email": email,
                "phone": payload.phone_number,
                "password_hash": hash_password(payload.password),
                "email_verified": False,
            },
        )
    if not user.get("password_hash"):
        if claim_workspace_id is not None:
            other_workspaces = db.count(
                "workspace_members",
                {"user_id": user.id, "status": "active", "workspace_id": {"$ne": claim_workspace_id}},
            )
            current = db.find_one("workspace_members", {"user_id": user.id, "workspace_id": claim_workspace_id, "status": "active"})
            current_role = db.find_by_id("roles", current.role_id) if current else None
            stronger = current_role is not None and not set(current_role.permissions) <= set(claim_role.permissions)
            if other_workspaces == 0 and not stronger:
                _require_strong(payload.password)
                user["full_name"] = payload.full_name.strip() or user.get("full_name")
                user["phone"] = payload.phone_number or user.get("phone")
                user["password_hash"] = hash_password(payload.password)
                return db.save("users", user)
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Use 'Forgot password' to set a password, then open this invite again.",
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="An account with this email already exists. Enter that account's current password to accept.",
        )
    return user


def _require_strong(password: str) -> None:
    try:
        check_new_password(password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{exc}.") from exc


def _ensure_membership(
    db: MongoStore,
    workspace: models.Workspace,
    user: models.User,
    role: models.Role,
) -> models.WorkspaceMember:
    membership = db.find_one("workspace_members", {"workspace_id": workspace.id, "user_id": user.id})
    if membership:
        # Re-joining never changes the role of someone already active (an invite must not demote an owner).
        if membership.get("status") != "active":
            membership = restore_membership(db, membership, role, user)
        return membership

    return db.insert(
        "workspace_members",
        {
            "workspace_id": workspace.id,
            "user_id": user.id,
            "role_id": role.id,
            "is_general_member": role.key == "core_member",
            "dues_status": "defaulter",
            "status": "active",
            "joined_at": datetime.utcnow(),
        },
    )


def _delivery_status(invitation: models.Invitation) -> str | None:
    """"sending" that never finished (the server restarted mid-send) reads as "failed"."""
    status = invitation.get("email_delivery_status")
    if status == "sending" and is_stale(invitation.get("email_sending_started_at")):
        return "failed"
    return status


def _is_expired(expires_at: datetime | None) -> bool:
    return bool(expires_at and expires_at < datetime.utcnow())


def _send_workspace_invitation_email(
    db: MongoStore,
    *,
    workspace: models.Workspace,
    inviter: models.User | None,
    role: models.Role,
    invitation: models.Invitation,
):
    integration = db.find_one("integrations", {"workspace_id": workspace.id, "provider": "google_workspace"})

    if gmail_send_available(integration):
        try:
            access_token, expires_at = access_token_for_integration(integration)
            integration["expires_at"] = expires_at
            integration["updated_at"] = datetime.utcnow()
            db.save("integrations", integration)
            google_result = send_gmail_invitation(
                access_token=access_token,
                connected_email=integration.get("connected_email") or "",
                sender_name=(inviter.full_name if inviter else None) or integration.get("connected_name") or workspace.name,
                to_email=invitation.email,
                workspace_name=workspace.name,
                role_name=role.name,
                token=invitation.token,
                note=invitation.get("note"),
                reply_to=inviter.email if inviter else None,
            )
            if google_result.status == "sent":
                return google_result
            smtp_result = send_invitation_email(
                to_email=invitation.email,
                workspace_name=workspace.name,
                role_name=role.name,
                token=invitation.token,
                note=invitation.get("note"),
                reply_to=inviter.email if inviter else None,
            )
            if smtp_result.status == "sent":
                return type(smtp_result)(
                    status=smtp_result.status,
                    error=google_result.error,
                    provider="smtp_fallback",
                    sender=smtp_result.sender,
                )
            return smtp_result
        except GoogleIntegrationError as exc:
            invitation["email_delivery_error"] = str(exc)[:500]

    return send_invitation_email(
        to_email=invitation.email,
        workspace_name=workspace.name,
        role_name=role.name,
        token=invitation.token,
        note=invitation.get("note"),
        reply_to=inviter.email if inviter else None,
    )
