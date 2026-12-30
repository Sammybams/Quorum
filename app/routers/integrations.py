from __future__ import annotations

import os
from datetime import datetime
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from .. import schemas
from ..database import MongoStore, get_db
from ..rbac import require_workspace_permission
from ..security import create_signed_token, decode_signed_token
from ..services.google import (
    GOOGLE_SCOPES,
    GoogleIntegrationError,
    build_google_authorization_url,
    calendar_available,
    exchange_google_code,
    gmail_send_available,
    get_google_profile,
    google_configured,
    store_google_tokens,
)
from ..services.fireflies import FirefliesError, list_fireflies_transcripts, verify_fireflies_key
from ..utils.secret_box import decrypt_secret, encrypt_secret
from ..services.ai import ai_configured, ai_usage_summary, credits_for, owner_email_unverified


router = APIRouter(prefix="/workspaces/{workspace_id}/integrations", tags=["integrations"])
callback_router = APIRouter(tags=["integrations"])


def _frontend_base() -> str:
    return (
        os.getenv("FRONTEND_URL")
        or os.getenv("PUBLIC_APP_URL")
        or os.getenv("APP_URL")
        or "http://localhost:3000"
    ).rstrip("/")


def _google_integration_out(workspace_id: int, integration) -> schemas.IntegrationOut:
    metadata = {
        "meet": "available",
        "gmail": "available" if gmail_send_available(integration) else ("reconnect_required" if integration else "available"),
        "calendar": "available" if calendar_available(integration) else ("reconnect_required" if integration else "available"),
    }
    return schemas.IntegrationOut(
        provider="google_workspace",
        status=integration.get("status", "not_connected") if integration else "not_connected",
        configured=google_configured(),
        connected_email=integration.get("connected_email") if integration else None,
        scopes=str(integration.get("scope") or "").split() if integration else [],
        connected_at=integration.get("connected_at") if integration else None,
        expires_at=integration.get("expires_at") if integration else None,
        metadata={**((integration.get("metadata") if integration else None) or {}), **metadata},
    )


@router.get("", response_model=list[schemas.IntegrationOut])
def list_integrations(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("integrations.manage")),
):
    google = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    return [
        _google_integration_out(workspace_id, google),
        _fireflies_integration_out(db.find_one("integrations", {"workspace_id": workspace_id, "provider": "fireflies"})),
    ]


def _fireflies_integration_out(integration) -> schemas.IntegrationOut:
    connected = bool(integration and integration.get("status") == "connected")
    return schemas.IntegrationOut(
        provider="fireflies",
        status="connected" if connected else "not_connected",
        configured=True,  # per-workspace: nothing to configure on the server
        connected_email=integration.get("connected_email") if connected else None,
        scopes=[],
        connected_at=integration.get("connected_at") if connected else None,
        expires_at=None,
        metadata={"connected_name": integration.get("connected_name") or ""} if connected else {},
    )


def fireflies_api_key(db: MongoStore, workspace_id: int) -> str | None:
    """The workspace's own Fireflies API key, decrypted, or None if not connected."""
    integration = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "fireflies"})
    if not integration or integration.get("status") != "connected":
        return None
    return decrypt_secret(integration.get("api_key_encrypted"))


@router.post("/fireflies", response_model=schemas.IntegrationOut)
def connect_fireflies(
    workspace_id: int,
    payload: schemas.FirefliesConnectRequest,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("integrations.manage")),
):
    api_key = payload.api_key.strip()
    try:
        account = verify_fireflies_key(api_key)
    except FirefliesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.utcnow()
    existing = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "fireflies"})
    values = {
        "workspace_id": workspace_id,
        "provider": "fireflies",
        "status": "connected",
        "api_key_encrypted": encrypt_secret(api_key),
        "connected_email": account.email,
        "connected_name": account.name,
        "connected_at": now,
        "updated_at": now,
    }
    if existing:
        existing.update(values)
        integration = db.save("integrations", existing)
    else:
        integration = db.insert("integrations", values)
    return _fireflies_integration_out(integration)


@router.delete("/fireflies", response_model=schemas.AuthStatusResponse)
def disconnect_fireflies(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("integrations.manage")),
):
    db.delete_one("integrations", {"workspace_id": workspace_id, "provider": "fireflies"})
    return schemas.AuthStatusResponse(message="Fireflies disconnected.")


@router.get("/fireflies/transcripts", response_model=list[schemas.FirefliesTranscriptSummaryOut])
def recent_fireflies_transcripts(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.manage")),
):
    api_key = fireflies_api_key(db, workspace_id)
    if not api_key:
        raise HTTPException(status_code=400, detail="Connect Fireflies in Integrations first.")
    try:
        transcripts = list_fireflies_transcripts(api_key)
    except FirefliesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [schemas.FirefliesTranscriptSummaryOut(**item.__dict__) for item in transcripts]


@router.get("/ai")
def ai_status(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("meetings.view")),
):
    """Whether AI drafting is available. Providers, models and setup stay server-side."""
    return {
        "available": ai_configured("meeting_minutes") or ai_configured("report_narrative"),
        "usage": ai_usage_summary(db, workspace_id),
        "credits_per_job": credits_for("meeting_minutes"),
        "needs_owner_verification": owner_email_unverified(db, workspace_id),
        "is_owner": db.find_by_id("workspaces", workspace_id).get("owner_user_id") == membership.user_id,
    }


@router.get("/status", response_model=schemas.IntegrationStatusOut)
def integration_status(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("meetings.view")),
):
    google = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    fireflies = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "fireflies"})
    google_connected = bool(google and google.get("status") == "connected")
    return schemas.IntegrationStatusOut(
        google_connected=google_connected,
        google_calendar=calendar_available(google),
        google_email=google.get("connected_email") if google_connected else None,
        fireflies_connected=bool(fireflies and fireflies.get("status") == "connected"),
    )


@router.post("/google/oauth/start", response_model=schemas.GoogleOAuthStartOut)
def start_google_oauth(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("integrations.manage")),
):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if not google_configured():
        raise HTTPException(status_code=400, detail="Google OAuth is not configured on the server")

    state = create_signed_token(
        str(workspace_id),
        900,
        {
            "type": "google_oauth",
            "workspace_id": workspace_id,
            "workspace_slug": workspace.slug,
            "user_id": membership.user_id,
        },
    )
    return schemas.GoogleOAuthStartOut(authorization_url=build_google_authorization_url(state=state))


@router.delete("/google", response_model=schemas.AuthStatusResponse)
def disconnect_google(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("integrations.manage")),
):
    db.delete_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    return schemas.AuthStatusResponse(message="Google Workspace disconnected.")


@callback_router.get("/integrations/google/callback")
def google_oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: MongoStore = Depends(get_db)):
    if not state:
        raise HTTPException(status_code=400, detail="Missing OAuth state.")
    state_payload = decode_signed_token(state, expected_type="google_oauth")
    if not state_payload:
        raise HTTPException(status_code=400, detail="Invalid OAuth state.")

    workspace_slug = state_payload.get("workspace_slug") or ""
    redirect_base = f"{_frontend_base()}/{workspace_slug}/settings/integrations"
    if error:
        return RedirectResponse(url=f"{redirect_base}?provider=google_workspace&status=error&message={quote(error)}", status_code=302)
    if not code:
        return RedirectResponse(url=f"{redirect_base}?provider=google_workspace&status=error&message={quote('Missing OAuth code')}", status_code=302)

    # Google sends the browser here, where Quorum can't tell whose browser it is. Hand over to the
    # Integrations page, which finishes as the signed-in person (see complete_google_oauth).
    return RedirectResponse(url=f"{redirect_base}?{urlencode({'google_code': code, 'google_state': state})}", status_code=302)


@router.post("/google/complete", response_model=schemas.IntegrationOut)
def complete_google_oauth(
    workspace_id: int,
    payload: schemas.GoogleOAuthComplete,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("integrations.manage")),
):
    """Finish connecting Google, only for the person who started it.

    Otherwise someone could send their own "connect Google" link to a victim, and the victim's
    Gmail and calendar would end up connected to the sender's workspace.
    """
    state = decode_signed_token(payload.state, expected_type="google_oauth")
    if not state or state.get("workspace_id") != workspace_id or state.get("user_id") != membership.user_id:
        raise HTTPException(status_code=400, detail="That Google sign-in has expired or was started by someone else. Click Connect Google to try again.")
    try:
        tokens = exchange_google_code(code=payload.code)
        profile = get_google_profile(access_token=tokens.access_token)
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)[:180]) from exc

    existing = db.find_one("integrations", {"workspace_id": workspace_id, "provider": "google_workspace"})
    values = {
        "workspace_id": workspace_id,
        "provider": "google_workspace",
        "status": "connected",
        "connected_email": profile.email,
        "connected_name": profile.name,
        "expires_at": tokens.expires_at,
        "scope": tokens.scope or " ".join(GOOGLE_SCOPES),
        "metadata": {"meet": "available", "gmail": "available"},
        "connected_at": existing.get("connected_at") if existing else datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    integration = existing or {}
    # Older versions stored plain tokens; carry over a refresh token Google didn't send again.
    previous_refresh = integration.get("refresh_token")
    integration.update(values)
    store_google_tokens(integration, tokens.access_token, tokens.refresh_token or previous_refresh)
    if existing:
        db.save("integrations", integration)
    else:
        db.insert("integrations", integration)
    return _google_integration_out(workspace_id, integration)
