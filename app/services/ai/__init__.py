"""Provider-agnostic AI for Quorum. Features import from here; see registry.py for settings."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from ...rate_limit import RateLimited, hit, wait_text
from ...email import email_configured
from .base import AIError
from .pricing import cost_usd, credits_for
from .registry import ai_configured, describe
from .tasks import GeneratedActionItem, MeetingMinutesDraft, generate_meeting_minutes, generate_report_narrative


def usage_logger(db: Any, workspace_id: int, user_id: int | None = None):
    """Record every AI attempt (provider, model, tokens, credits, cost, outcome) in `ai_usage`."""

    def log(attempt: dict[str, Any]) -> None:
        charge = {
            "credits": credits_for(attempt.get("task", "")) if attempt.get("ok") else 0,
            "cost_usd": cost_usd(attempt.get("model"), attempt.get("input_tokens"), attempt.get("output_tokens")),
        }
        db.insert("ai_usage", {**attempt, **charge, "workspace_id": workspace_id, "user_id": user_id, "created_at": datetime.utcnow()})

    return log


# Longest transcript we send to the AI: about five hours of talk. Longer ones are kept, but
# minutes stay a manual draft.
MAX_TRANSCRIPT_CHARS = 200_000
# AI credits per workspace per calendar month (UTC); see pricing.py for what a job costs.
# A workspace document can override it with `ai_monthly_credits` (e.g. after buying extra).
DEFAULT_MONTHLY_CREDITS = 20
# Before credits, each draft counted as one. Saved overrides and usage from then convert at this rate.
CREDITS_PER_OLD_DRAFT = 10


def monthly_credits(workspace: Any) -> int:
    if workspace:
        override = workspace.get("ai_monthly_credits")
        if isinstance(override, int) and override >= 0:
            return override
        drafts = workspace.get("ai_monthly_quota")
        if isinstance(drafts, int) and drafts >= 0:
            return drafts * CREDITS_PER_OLD_DRAFT
    try:
        return max(0, int(os.getenv("AI_MONTHLY_CREDITS") or DEFAULT_MONTHLY_CREDITS))
    except ValueError:
        return DEFAULT_MONTHLY_CREDITS


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = datetime(now.year, now.month, 1)
    end = datetime(now.year + 1, 1, 1) if now.month == 12 else datetime(now.year, now.month + 1, 1)
    return start, end


def ai_usage_summary(db: Any, workspace_id: int, now: datetime | None = None) -> dict[str, Any]:
    """AI credits used this month. Failed tries are free."""
    start, end = _month_bounds(now or datetime.utcnow())
    rows = db.find_many("ai_usage", {"workspace_id": workspace_id, "ok": True, "created_at": {"$gte": start, "$lt": end}})
    used = sum(CREDITS_PER_OLD_DRAFT if row.get("credits") is None else row["credits"] for row in rows)
    limit = monthly_credits(db.find_by_id("workspaces", workspace_id))
    return {"used": used, "limit": limit, "remaining": max(0, limit - used), "resets_on": end.date().isoformat()}


def ai_quota_message(db: Any, workspace_id: int, task: str) -> str | None:
    usage = ai_usage_summary(db, workspace_id)
    needed = credits_for(task)
    if usage["remaining"] >= needed:
        return None
    reset = datetime.fromisoformat(usage["resets_on"])
    left = f"{usage['remaining']} of its {usage['limit']} AI credits left this month"
    return f"This workspace has {left}, and this needs {needed}. Credits reset on {reset.day} {reset:%B}."


def owner_email_unverified(db: Any, workspace_id: int) -> bool:
    """Free AI is only for workspaces whose owner has a real inbox. Not enforced when this server
    can't send email, since nobody could verify."""
    if not email_configured():
        return False
    workspace = db.find_by_id("workspaces", workspace_id)
    owner = db.find_by_id("users", workspace.get("owner_user_id")) if workspace else None
    return bool(owner and not owner.get("email_verified"))


def ai_block_message(db: Any, workspace_id: int, user_id: int | None, task: str) -> str | None:
    """Why AI can't run right now, or None."""
    if owner_email_unverified(db, workspace_id):
        return "The workspace owner needs to verify their email before AI can be used. They can do this in Integrations."
    return ai_quota_message(db, workspace_id, task) or ai_rate_limit_message(workspace_id, user_id)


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
    "credits_for",
    "monthly_credits",
    "owner_email_unverified",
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
