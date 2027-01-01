import re
import time
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from ..rate_limit import enforce, limit_password_tries
from ..jobs import run_in_background
from ..email import EmailResult, email_configured, send_password_reset_email, send_verification_email
from .. import models, schemas, team, two_step
from ..database import MongoStore, get_db
from ..addresses import find_workspace, require_free
from ..demo_seed import ensure_demo_workspace
from ..membership import sync_workspace_members_from_legacy
from ..new_workspace import start_workspace
from ..rbac import DEMO_MESSAGE, ensure_default_roles, get_current_user, hydrate_user
from ..utils.urls import validate_public_slug
from ..security import (
    create_access_token,
    create_email_token,
    create_refresh_token,
    create_reset_token,
    decode_signed_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
# Checked when an email has no account, so a wrong email takes as long as a wrong password and
# response times don't reveal who has an account.
_NO_ACCOUNT_HASH = hash_password("no account has this password")
NOISY_WORKSPACE_MARKERS = ("test", "demo", "sample", "http", "sandbox")


def _auth_response(
    db: MongoStore,
    workspace: models.Workspace,
    membership: models.WorkspaceMember,
    user: models.User | None = None,
    memberships: list[models.WorkspaceMember] | None = None,
) -> schemas.AuthLoginResponse:
    user = user or db.find_by_id("users", membership.user_id)
    # Keep system roles in sync with the code once per sign-in (not on every request).
    synced_roles = {role.id: role for role in ensure_default_roles(db, workspace.id).values()}
    if memberships is not None:
        # Reuse memberships the caller already loaded; refresh only this workspace's synced roles.
        for item in memberships:
            if item.workspace_id == workspace.id and item.role_id in synced_roles:
                item.role = synced_roles[item.role_id]
        user.workspace_memberships = memberships
    else:
        hydrate_user(db, user)
    role = next((item.role for item in user.workspace_memberships if item.id == membership.id and item.role), None)
    if role is None:
        role = db.find_by_id("roles", membership.role_id)
    access_token, refresh_token = _issue_session_tokens(db, user.id, workspace.id, membership.id, role.key)
    return schemas.AuthLoginResponse(
        workspace_slug=workspace.slug,
        workspace_name=workspace.name,
        member_id=membership.id,
        member_name=user.full_name,
        member_role=role.name,
        user_id=membership.user_id,
        role_key=role.key,
        access_token=access_token,
        refresh_token=refresh_token,
        workspaces=[_workspace_member_out(item) for item in user.workspace_memberships],
    )


def _workspace_member_out(membership: models.WorkspaceMember) -> schemas.AuthMeWorkspace:
    return schemas.AuthMeWorkspace(
        workspace_slug=membership.workspace.slug,
        workspace_name=membership.workspace.name,
        member_id=membership.id,
        role=membership.role.name,
        role_key=membership.role.key,
        permissions=membership.role.permissions,
    )


def _membership_sort_key(membership: models.WorkspaceMember) -> tuple[int, str]:
    workspace = membership.get("workspace")
    name = workspace.name.lower() if workspace else ""
    slug = workspace.slug.lower() if workspace else ""
    noisy = 1 if any(marker in f"{name} {slug}" for marker in NOISY_WORKSPACE_MARKERS) else 0
    return noisy, name


def _load_memberships(db: MongoStore, user_id: int) -> list[models.WorkspaceMember]:
    memberships = db.find_many("workspace_members", {"user_id": user_id, "status": "active"})
    workspaces = db.find_by_ids("workspaces", (m.workspace_id for m in memberships))
    roles = db.find_by_ids("roles", (m.role_id for m in memberships))
    for membership in memberships:
        membership.workspace = workspaces.get(membership.workspace_id)
        membership.role = roles.get(membership.role_id)
    memberships = [membership for membership in memberships if membership.workspace and membership.role]
    return sorted(memberships, key=_membership_sort_key)


def _sync_memberships_for_email(db: MongoStore, email: str) -> None:
    legacy_members = db.find_many("members", {"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}})
    workspace_ids = {member.workspace_id for member in legacy_members if member.get("workspace_id")}
    for workspace_id in workspace_ids:
        workspace = db.find_by_id("workspaces", workspace_id)
        if not workspace:
            continue
        ensure_default_roles(db, workspace.id)
        sync_workspace_members_from_legacy(db, workspace)


def _issue_session_tokens(
    db: MongoStore,
    user_id: int,
    workspace_id: int | None,
    member_id: int | None,
    role_key: str | None,
) -> tuple[str, str]:
    access_token = create_access_token(str(user_id), {"workspace_id": workspace_id, "member_id": member_id, "role": role_key})
    refresh_token = create_refresh_token(str(user_id), {"workspace_id": workspace_id, "member_id": member_id, "role": role_key})
    access_payload = decode_signed_token(access_token, expected_type="access")
    refresh_payload = decode_signed_token(refresh_token, expected_type="refresh")
    db.insert(
        "auth_sessions",
        {
            "user_id": user_id,
            "workspace_id": workspace_id,
            "member_id": member_id,
            "role_key": role_key,
            "access_jti": access_payload["jti"] if access_payload else None,
            "refresh_jti": refresh_payload["jti"] if refresh_payload else None,
            "expires_at": datetime.utcfromtimestamp(refresh_payload["exp"]) if refresh_payload else None,
            "revoked_at": None,
        },
    )
    return access_token, refresh_token


def _create_email_verification(db: MongoStore, user: models.User) -> EmailResult:
    token = create_email_token(str(user.id))
    payload = decode_signed_token(token, expected_type="email_verification")
    db.insert(
        "email_verification_tokens",
        {
            "user_id": user.id,
            "token": token,
            "expires_at": datetime.utcfromtimestamp(payload["exp"]) if payload else None,
            "used_at": None,
        },
    )
    return send_verification_email(to_email=user.email, full_name=user.full_name, token=token)


def _create_password_reset(db: MongoStore, user: models.User) -> None:
    token = create_reset_token(str(user.id))
    payload = decode_signed_token(token, expected_type="password_reset")
    db.insert(
        "password_reset_tokens",
        {
            "user_id": user.id,
            "token": token,
            "expires_at": datetime.utcfromtimestamp(payload["exp"]) if payload else None,
            "used_at": None,
        },
    )
    send_password_reset_email(to_email=user.email, full_name=user.full_name, token=token)


@router.post("/register", response_model=schemas.AuthLoginResponse, status_code=201)
def register(request: Request, payload: schemas.AuthRegisterRequest, db: MongoStore = Depends(get_db)):
    enforce(request, "register", limit=10, window=3600)
    workspace_slug = validate_public_slug(payload.workspace_slug, kind="web")
    admin_email = payload.admin_email.strip().lower()

    require_free(db, workspace_slug)
    if db.find_one("users", {"email": admin_email}):
        raise HTTPException(status_code=409, detail="You already have a Quorum account with this email. Sign in, then create your association from there.")

    user = db.insert(
        "users",
        {
            "full_name": payload.admin_name.strip(),
            "email": admin_email,
            "phone": payload.phone_number.strip() if payload.phone_number else None,
            "password_hash": hash_password(payload.password),
            "email_verified": False,
        },
    )
    workspace, membership = start_workspace(
        db, user, name=payload.organization_name, slug=workspace_slug, university=payload.university,
        body_type=payload.body_type, faculty=payload.faculty, admin_role=payload.admin_role,
    )
    _create_email_verification(db, user)

    return _auth_response(db, workspace, membership)


@router.post("/login", response_model=schemas.AuthLoginResponse | schemas.CodeNeeded)
def login(request: Request, payload: schemas.AuthLoginRequest, db: MongoStore = Depends(get_db)):
    # Per network (campuses share NAT, so keep this generous) and per account.
    enforce(request, "login-ip", limit=60, window=900)
    email = payload.email.strip().lower()
    limit_password_tries(request, email)
    workspace_slug = payload.workspace_slug.strip().lower() if payload.workspace_slug else None
    moved = find_workspace(db, workspace_slug) if workspace_slug else None
    workspace_slug = moved.slug if moved else workspace_slug

    user = db.find_one("users", {"email": email})
    if not user:
        verify_password(payload.password or "", _NO_ACCOUNT_HASH)
        raise HTTPException(status_code=401, detail="Invalid login details")

    password = payload.password or ""
    if not password:
        raise HTTPException(status_code=401, detail="Password is required")
    if not user.get("password_hash"):
        # Accounts created by an admin (or migrated) have no password yet. Never let the first
        # person to type one claim the account; ownership of the inbox must be proven first.
        raise HTTPException(
            status_code=401,
            detail="This account has no password yet. Use 'Forgot password' to set one from your email.",
        )
    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid login details")
    # The page sends the password again with the code, so there's no half-signed-in state to steal.
    if two_step.needs_code(request, db, user, payload.code):
        return schemas.CodeNeeded()

    all_memberships = _load_memberships(db, user.id)
    if not all_memberships:
        _sync_memberships_for_email(db, email)
        all_memberships = _load_memberships(db, user.id)

    memberships = all_memberships
    if workspace_slug:
        memberships = [membership for membership in all_memberships if membership.workspace.slug == workspace_slug]
        if not memberships:
            # The requested workspace may only have an un-synced legacy member record.
            _sync_memberships_for_email(db, email)
            all_memberships = _load_memberships(db, user.id)
            memberships = [membership for membership in all_memberships if membership.workspace.slug == workspace_slug]

    if not memberships:
        raise HTTPException(status_code=401, detail="No active workspace membership found")

    if workspace_slug or len(memberships) == 1:
        membership = memberships[0]
        return _auth_response(db, membership.workspace, membership, user, all_memberships)

    access_token, refresh_token = _issue_session_tokens(db, user.id, None, None, None)
    return schemas.AuthLoginResponse(
        workspace_slug="",
        workspace_name="",
        member_id=0,
        member_name=user.full_name,
        member_role="",
        user_id=user.id,
        role_key=None,
        access_token=access_token,
        refresh_token=refresh_token,
        workspaces=[_workspace_member_out(membership) for membership in memberships],
    )


@router.post("/demo-login", response_model=schemas.AuthLoginResponse)
def demo_login(request: Request, db: MongoStore = Depends(get_db)):
    enforce(request, "demo-login", limit=30, window=3600)
    workspace, membership = ensure_demo_workspace(db)
    return _auth_response(db, workspace, membership)


@router.get("/me", response_model=schemas.AuthMeResponse)
def me(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)):
    hydrate_user(db, user)
    return schemas.AuthMeResponse(
        user=user,
        workspaces=[_workspace_member_out(membership) for membership in user.workspace_memberships],
    )


@router.patch("/me", response_model=schemas.UserOut)
def update_me(payload: schemas.ProfileUpdate, user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)):
    """Your own name and phone number. The email stays as it is: it's what you sign in with, and it has been confirmed."""
    if two_step.is_demo_user(db, user.id):
        raise HTTPException(status_code=403, detail=DEMO_MESSAGE)
    return db.update_one("users", {"id": user.id}, {"full_name": payload.full_name, "phone": payload.phone or None})


@router.post("/refresh-token", response_model=schemas.AuthLoginResponse)
def refresh_token(request: Request, payload: schemas.RefreshTokenRequest, db: MongoStore = Depends(get_db)):
    enforce(request, "refresh", limit=240, window=900)
    refresh_payload = decode_signed_token(payload.refresh_token, expected_type="refresh")
    if not refresh_payload:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    session = db.find_one("auth_sessions", {"refresh_jti": refresh_payload["jti"], "revoked_at": None})
    if not session:
        raise HTTPException(status_code=401, detail="Refresh session not found")

    user = db.find_by_id("users", int(refresh_payload["sub"]))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    db.update_one("auth_sessions", {"id": session.id}, {"revoked_at": datetime.utcnow()})
    if session.get("member_id") and not db.find_one("workspace_members", {"id": session.get("member_id"), "status": "active"}):
        raise HTTPException(status_code=401, detail="You no longer have access to this workspace. Sign in again.")
    access_token, refresh_token_value = _issue_session_tokens(
        db,
        user.id,
        session.get("workspace_id"),
        session.get("member_id"),
        session.get("role_key"),
    )

    if session.get("workspace_id") and session.get("member_id"):
        workspace = db.find_by_id("workspaces", session.get("workspace_id"))
        membership = db.find_by_id("workspace_members", session.get("member_id"))
        role = db.find_by_id("roles", membership.role_id) if membership else None
        if workspace and membership and role:
            hydrate_user(db, user)
            return schemas.AuthLoginResponse(
                workspace_slug=workspace.slug,
                workspace_name=workspace.name,
                member_id=membership.id,
                member_name=user.full_name,
                member_role=role.name,
                user_id=user.id,
                role_key=role.key,
                access_token=access_token,
                refresh_token=refresh_token_value,
                workspaces=[_workspace_member_out(item) for item in user.workspace_memberships],
            )

    hydrate_user(db, user)
    return schemas.AuthLoginResponse(
        workspace_slug="",
        workspace_name="",
        member_id=0,
        member_name=user.full_name,
        member_role="",
        user_id=user.id,
        role_key=None,
        access_token=access_token,
        refresh_token=refresh_token_value,
        workspaces=[_workspace_member_out(item) for item in user.workspace_memberships],
    )


@router.post("/logout", response_model=schemas.AuthStatusResponse)
def logout(payload: schemas.LogoutRequest, db: MongoStore = Depends(get_db)):
    access_payload = decode_signed_token(payload.access_token or "", expected_type="access") if payload.access_token else None
    refresh_payload = decode_signed_token(payload.refresh_token or "", expected_type="refresh") if payload.refresh_token else None

    if access_payload:
        if not db.find_one("revoked_tokens", {"jti": access_payload["jti"]}):
            db.insert(
                "revoked_tokens",
                {
                    "jti": access_payload["jti"],
                    "expires_at": datetime.utcfromtimestamp(access_payload["exp"]),
                },
            )
    if refresh_payload:
        db.update_one("auth_sessions", {"refresh_jti": refresh_payload["jti"]}, {"revoked_at": datetime.utcnow()})
    return schemas.AuthStatusResponse(message="Signed out")


@router.post("/forgot-password", response_model=schemas.AuthStatusResponse)
def forgot_password(request: Request, payload: schemas.ForgotPasswordRequest, db: MongoStore = Depends(get_db)):
    enforce(request, "forgot-ip", limit=10, window=3600)
    enforce(request, "forgot-email", limit=3, window=3600, key=payload.email.strip().lower(),
            message="A reset link was already sent recently. Check your inbox, or try again in an hour.")
    user = db.find_one("users", {"email": payload.email.strip().lower()})
    if user:
        # In the background, so the reply takes the same time whether or not the account exists.
        run_in_background("password-reset-email", _create_password_reset, db, user)
    return schemas.AuthStatusResponse(message="If the account exists, a reset link has been sent.")


@router.post("/reset-password", response_model=schemas.AuthStatusResponse)
def reset_password(request: Request, payload: schemas.ResetPasswordRequest, db: MongoStore = Depends(get_db)):
    enforce(request, "reset-password", limit=20, window=3600)
    token_payload = decode_signed_token(payload.token, expected_type="password_reset")
    if not token_payload:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
    reset_record = db.find_one("password_reset_tokens", {"token": payload.token, "used_at": None})
    if not reset_record:
        raise HTTPException(status_code=400, detail="Reset token has already been used")

    user = db.find_by_id("users", int(token_payload["sub"]))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    db.update_one("users", {"id": user.id}, {"password_hash": hash_password(payload.password), "password_changed_at": int(time.time()), "email_verified": True})
    db.update_many("password_reset_tokens", {"user_id": user.id, "used_at": None}, {"used_at": datetime.utcnow()})
    db.update_many("auth_sessions", {"user_id": user.id, "revoked_at": None}, {"revoked_at": datetime.utcnow()})
    return schemas.AuthStatusResponse(message="Password updated successfully.")


# --- Two-step sign-in ---


def _confirm_password(request: Request, db: MongoStore, user: models.User, password: str) -> None:
    if two_step.is_demo_user(db, user.id):
        raise HTTPException(status_code=403, detail=DEMO_MESSAGE)
    enforce(request, "confirm-password", limit=10, window=3600, key=str(user.id))
    if not verify_password(password, user.get("password_hash")):
        raise HTTPException(status_code=403, detail="That password isn't right.")


@router.get("/two-step", response_model=schemas.TwoStepStatus)
def two_step_status(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)):
    record = two_step.find(db, user.id)
    demo = two_step.is_demo_user(db, user.id)
    # Only asked of owners: theirs is the one that holds their association back.
    waiting = email_configured() and not user.get("email_verified") and db.find_one("workspaces", {"owner_user_id": user.id})
    return schemas.TwoStepStatus(
        on=record is not None,
        required=not demo and two_step.is_required(db, user.id),
        available=not demo,
        recovery_codes_left=len(record.recovery_hashes) if record else 0,
        confirm_email=user.email if waiting else None,
        reviews_associations=team.role_of(db, user) is not None,
    )


@router.post("/two-step/setup", response_model=schemas.TwoStepSetup)
def set_up_two_step(
    request: Request, payload: schemas.PasswordConfirm, user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)
):
    """Start turning it on. Nothing changes until a code from the app comes back."""
    _confirm_password(request, db, user, payload.password)
    if two_step.find(db, user.id):
        raise HTTPException(status_code=409, detail="Two-step sign-in is already on.")
    secret = two_step.begin(db, user)
    return schemas.TwoStepSetup(secret=secret, app_link=two_step.app_link(secret, user.email))


@router.post("/two-step/turn-on", response_model=schemas.TwoStepOn)
def turn_on_two_step(
    request: Request,
    payload: schemas.TwoStepTurnOn,
    authorization: str = Header(),
    user: models.User = Depends(get_current_user),
    db: MongoStore = Depends(get_db),
):
    if two_step.is_demo_user(db, user.id):
        raise HTTPException(status_code=403, detail=DEMO_MESSAGE)
    codes = two_step.turn_on(request, db, user, payload.code)
    # Someone who already got in with a stolen password shouldn't stay in.
    db.update_one("users", {"id": user.id}, {"signed_out_at": int(time.time())})
    db.update_many("auth_sessions", {"user_id": user.id, "revoked_at": None}, {"revoked_at": datetime.utcnow()})
    current = decode_signed_token(authorization.split(" ", 1)[1], expected_type="access") or {}
    access_token, refresh_token = _issue_session_tokens(
        db, user.id, current.get("workspace_id"), current.get("member_id"), current.get("role")
    )
    return schemas.TwoStepOn(recovery_codes=codes, access_token=access_token, refresh_token=refresh_token)


@router.post("/two-step/recovery-codes", response_model=schemas.RecoveryCodes)
def new_recovery_codes(
    request: Request, payload: schemas.PasswordAndCode, user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)
):
    _confirm_password(request, db, user, payload.password)
    two_step.check_code(request, db, user, payload.code)
    return schemas.RecoveryCodes(recovery_codes=two_step.replace_recovery_codes(db, user))


@router.post("/two-step/turn-off", response_model=schemas.AuthStatusResponse)
def turn_off_two_step(
    request: Request, payload: schemas.PasswordAndCode, user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)
):
    """A recovery code works here too, so a lost phone can be replaced."""
    _confirm_password(request, db, user, payload.password)
    two_step.check_code(request, db, user, payload.code, allow_recovery=True)
    two_step.turn_off(db, user)
    return schemas.AuthStatusResponse(message="Two-step sign-in is off.")


@router.post("/resend-verification", response_model=schemas.AuthStatusResponse)
def resend_verification(user: models.User = Depends(get_current_user), db: MongoStore = Depends(get_db)):
    if user.get("email_verified"):
        return schemas.AuthStatusResponse(message="Your email is already confirmed.")
    if not email_configured():
        raise HTTPException(status_code=503, detail="Confirmation emails can't be sent right now. Try again later.")
    enforce(None, "resend-verification", limit=3, window=3600, key=str(user.id),
            message="We already sent you a few links. Check your inbox and spam folder, or try again in an hour.")
    if _create_email_verification(db, user).status != "sent":
        raise HTTPException(status_code=502, detail="We couldn't send the email. Try again in a few minutes.")
    return schemas.AuthStatusResponse(message=f"We sent a link to {user.email}. Open it to confirm your email.")


@router.post("/verify-email", response_model=schemas.AuthStatusResponse)
def verify_email(request: Request, payload: schemas.VerifyEmailRequest, db: MongoStore = Depends(get_db)):
    enforce(request, "verify-email", limit=30, window=3600)
    token_payload = decode_signed_token(payload.token, expected_type="email_verification")
    if not token_payload:
        raise HTTPException(status_code=400, detail="This link has expired or isn't complete. Sign in and ask for a new one.")
    verification = db.find_one("email_verification_tokens", {"token": payload.token, "used_at": None})
    if not verification:
        raise HTTPException(status_code=400, detail="This link has already been used. If your email isn't confirmed, sign in and ask for a new one.")
    user = db.find_by_id("users", int(token_payload["sub"]))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    db.update_one("users", {"id": user.id}, {"email_verified": True})
    db.update_one("email_verification_tokens", {"id": verification.id}, {"used_at": datetime.utcnow()})
    return schemas.AuthStatusResponse(message="Your email is confirmed.")
