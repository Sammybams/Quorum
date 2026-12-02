"""Paged list responses: `?limit=&offset=` in, `{items, total, limit, offset}` out."""

from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import Query

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


@dataclass(frozen=True)
class PageParams:
    limit: int
    offset: int


def page_params(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Items per page (max 200)."),
    offset: int = Query(0, ge=0, description="Items to skip."),
) -> PageParams:
    return PageParams(limit=limit, offset=offset)


def contains(text: str) -> dict:
    """Case-insensitive "contains" match for a search box, with the user's text taken literally."""
    return {"$regex": re.escape(text.strip()), "$options": "i"}
