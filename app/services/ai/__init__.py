"""Provider-agnostic AI for Quorum. Features import from here; see registry.py for settings."""

from __future__ import annotations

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
