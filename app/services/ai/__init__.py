"""Provider-agnostic AI for Quorum. Features import from here; see registry.py for settings."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from ...rate_limit import RateLimited, hit, wait_text
from .base import AIError
from .registry import ai_configured, describe
from .tasks import GeneratedActionItem, MeetingMinutesDraft, generate_meeting_minutes, generate_report_narrative


def usage_logger(db: Any, workspace_id: int, user_id: int | None = None):
    """Record every AI attempt (provider, model, tokens, outcome) in `ai_usage`."""

    def log(attempt: dict[str, Any]) -> None:
        db.insert("ai_usage", {**attempt, "workspace_id": workspace_id, "user_id": user_id, "created_at": datetime.utcnow()})

    return log


# Longest transcript we send to the AI: about five hours of talk. Longer ones are kept, but
# minutes stay a manual draft.
MAX_TRANSCRIPT_CHARS = 200_000
# AI drafts per workspace per calendar month (UTC). A workspace document can override it
# with `ai_monthly_quota` (e.g. after buying extra credits).
DEFAULT_MONTHLY_QUOTA = 100


def monthly_quota(workspace: Any) -> int:
    override = workspace.get("ai_monthly_quota") if workspace else None
    if isinstance(override, int) and override >= 0:
        return override
    try:
        return max(0, int(os.getenv("AI_MONTHLY_QUOTA", DEFAULT_MONTHLY_QUOTA)))
    except ValueError:
        return DEFAULT_MONTHLY_QUOTA


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = datetime(now.year, now.month, 1)
    end = datetime(now.year + 1, 1, 1) if now.month == 12 else datetime(now.year, now.month + 1, 1)
    return start, end


def ai_usage_summary(db: Any, workspace_id: int, now: datetime | None = None) -> dict[str, Any]:
    """AI drafts used this month. One successful generation is one credit; failed tries are free."""
    start, end = _month_bounds(now or datetime.utcnow())
    used = db.count("ai_usage", {"workspace_id": workspace_id, "ok": True, "created_at": {"$gte": start, "$lt": end}})
    limit = monthly_quota(db.find_by_id("workspaces", workspace_id))
    return {"used": used, "limit": limit, "remaining": max(0, limit - used), "resets_on": end.date().isoformat()}


def ai_quota_message(db: Any, workspace_id: int) -> str | None:
    usage = ai_usage_summary(db, workspace_id)
    if usage["used"] < usage["limit"]:
        return None
    reset = datetime.fromisoformat(usage["resets_on"])
    return f"This workspace has used all {usage['limit']} AI drafts for this month. They reset on {reset.day} {reset:%B}."


def ai_block_message(db: Any, workspace_id: int, user_id: int | None) -> str | None:
    """Why AI can't run right now (monthly quota, then the short-term brake), or None."""
    return ai_quota_message(db, workspace_id) or ai_rate_limit_message(workspace_id, user_id)


def ai_rate_limit_message(workspace_id: int, user_id: int | None) -> str | None:
    """Short-term brake on AI calls (cost protection). Returns a message when over the limit."""
    try:
        if user_id is not None:
            hit("ai-user", str(user_id), limit=20, window=3600)
        hit("ai-workspace", str(workspace_id), limit=100, window=86_400)
    except RateLimited as exc:
        return f"AI has been used a lot in a short time. Try again in {wait_text(exc.retry_after)}."
    return None


__all__ = [
    "MAX_TRANSCRIPT_CHARS",
    "ai_block_message",
    "ai_quota_message",
    "ai_usage_summary",
    "monthly_quota",
    "ai_rate_limit_message",
    "AIError",
    "GeneratedActionItem",
    "MeetingMinutesDraft",
    "ai_configured",
    "describe",
    "generate_meeting_minutes",
    "generate_report_narrative",
    "usage_logger",
]
