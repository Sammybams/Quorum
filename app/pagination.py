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


def paged(db, collection: str, query: dict, sort: list, page: PageParams, out=None):
    """One page of `collection` as a Page, newest-first sorts ending on id so pages stay stable."""
    from .schemas import Page  # imported here: schemas imports nothing from this module, but keep it lazy

    if not any(key == "id" for key, _ in sort):
        sort = [*sort, ("id", -1)]
    rows = db.find_many(collection, query, sort=sort, limit=page.limit, skip=page.offset)
    items = out(rows) if out else rows
    return Page(items=items, total=db.count(collection, query), limit=page.limit, offset=page.offset)
