"""Provider-agnostic AI for Quorum. Features import from here; see registry.py for settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .base import AIError
from .registry import ai_configured, describe
from .tasks import GeneratedActionItem, MeetingMinutesDraft, generate_meeting_minutes, generate_report_narrative


def usage_logger(db: Any, workspace_id: int, user_id: int | None = None):
    """Record every AI attempt (provider, model, tokens, outcome) in `ai_usage`."""

    def log(attempt: dict[str, Any]) -> None:
        db.insert("ai_usage", {**attempt, "workspace_id": workspace_id, "user_id": user_id, "created_at": datetime.utcnow()})

    return log


__all__ = [
    "AIError",
    "GeneratedActionItem",
    "MeetingMinutesDraft",
    "ai_configured",
    "describe",
    "generate_meeting_minutes",
    "generate_report_narrative",
    "usage_logger",
]
