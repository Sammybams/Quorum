"""Public URL rules shared by workspaces, short links and public pages.

Public pages are scoped to the workspace that owns them:
    /{workspace_slug}                    (admin app lives under /{workspace_slug}/dashboard etc.)
    /{workspace_slug}/donate/{campaign}  fundraising page
    /{workspace_slug}/e/{event}          event page
    /{workspace_slug}/pay/{cycle_id}     students pay dues, then see their receipt
    /portal/{workspace_slug}             public portal
Short links stay platform-wide and short: /{link_slug}.
"""

import os
import re

from fastapi import HTTPException

# Top-level paths owned by the frontend. Neither a workspace nor a short link may take one of
# these, or it would shadow a real page. Keep in sync with RESERVED_PATHS in frontend/middleware.ts.
RESERVED_TOP_LEVEL = {
    "about", "admin", "announcements", "api", "app", "auth", "budgets", "campaigns", "dashboard",
    "donate", "dues", "e", "events", "favicon.ico", "forgot-password", "fundraising", "help",
    "invites", "join", "link-expired", "links", "login", "logout", "meetings", "members",
    "payments", "portal", "pricing", "privacy", "public", "r", "register", "report", "reports",
    "reset-password", "robots.txt", "session", "settings", "signup", "sitemap.xml", "static",
    "support", "tasks", "terms", "verify-email", "w", "www", "_next",
}

_slug_pattern = re.compile(r"[^a-z0-9]+")


def normalize_slug(value: str) -> str:
    return _slug_pattern.sub("-", value.strip().lower()).strip("-")


def validate_public_slug(value: str, *, kind: str) -> str:
    """Normalise a workspace or short-link slug and reject reserved names."""
    slug = normalize_slug(value)
    if len(slug) < 2:
        raise HTTPException(status_code=422, detail=f"The {kind} address must be at least 2 letters or numbers.")
    if slug in RESERVED_TOP_LEVEL:
        raise HTTPException(status_code=409, detail=f"'{slug}' is reserved by Quorum. Choose a different {kind} address.")
    return slug


def app_base_url() -> str:
    """Public base URL of the frontend (where public pages and short links are served)."""
    return (
        os.getenv("APP_URL")
        or os.getenv("PUBLIC_APP_URL")
        or os.getenv("FRONTEND_URL")
        or "http://localhost:3000"
    ).rstrip("/")


def campaign_path(workspace_slug: str, campaign_slug: str) -> str:
    return f"/{workspace_slug}/donate/{campaign_slug}"


def event_path(workspace_slug: str, event_slug: str) -> str:
    return f"/{workspace_slug}/e/{event_slug}"


def dues_pay_path(workspace_slug: str, cycle_id: int) -> str:
    return f"/{workspace_slug}/pay/{cycle_id}"
