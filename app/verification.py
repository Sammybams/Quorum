"""The "Verified" badge: someone at Quorum has checked that an association is who it says it is.

The badge belongs to the name and web address that were checked. Changing either one takes it away
until we check again, so nobody can get verified as one association and then pose as another.

The workspace holds where things stand now. Every decision is also kept in "verification_reviews", with what
the reviewer found and the files they saw. Those stay with the Quorum team: people who tap the badge only see
which kinds of check were done, from CHECKS below, and a note the reviewer wrote for them.
"""

from __future__ import annotations

from datetime import datetime

from bson.binary import Binary
from fastapi import HTTPException

from .database import DESC, Doc, MongoStore

PENDING, VERIFIED, DECLINED = "pending", "verified", "declined"

# What a reviewer can check: key -> (title, what people who tap the badge are told).
CHECKS = {
    "school_page": ("Listed by the school", "The school's website or a school notice names this association or its officers."),
    "school_staff": ("Confirmed by school staff", "Someone who works at the school confirmed this association."),
    "officer": ("Run by an officer", "The person who set up this account was shown to hold office in the association."),
    "document": ("Official document seen", "We saw a letter, constitution or certificate for this association."),
    "official_pages": ("Matches its official pages", "The association's known social media or notice board points to this account."),
}

MAX_FILE_BYTES = 4_000_000  # the website can't pass on more than about 4.5 MB
MAX_FILES = 5
_SIGNATURES = {b"%PDF-": ("application/pdf", "pdf"), b"\xff\xd8\xff": ("image/jpeg", "jpg"), b"\x89PNG\r\n\x1a\n": ("image/png", "png")}


def _same(workspace, record: dict) -> bool:
    return record.get("name") == workspace.get("name") and record.get("slug") == workspace.get("slug")


def is_verified(workspace) -> bool:
    record = (workspace or {}).get("verification") or {}
    return record.get("status") == VERIFIED and _same(workspace, record)


def state(workspace) -> str:
    """none, pending, verified, declined, or changed (it was verified under another name or address)."""
    record = workspace.get("verification") or {}
    status = record.get("status")
    if not status:
        return "none"
    if status == VERIFIED and not _same(workspace, record):
        return "changed"
    return status


def ask(db: MongoStore, workspace, user, *, school: str, proof: str, link: str | None) -> None:
    db.update_one("workspaces", {"id": workspace.id}, {"verification": {
        "status": PENDING, "school": school, "proof": proof, "link": link,
        "name": workspace.name, "slug": workspace.slug,
        "requested_by_user_id": user.id, "requested_at": datetime.utcnow(),
    }})


# --- Evidence ---------------------------------------------------------------------------------


def files(db: MongoStore, filter: dict) -> list:
    """What was uploaded, without the contents, which are large."""
    return [Doc(item) for item in db.collection("verification_files").find(filter, {"_id": 0, "data": 0}).sort("id", 1)]


def waiting_files(db: MongoStore, workspace_id: int) -> list:
    """Files added for a decision that hasn't been made yet."""
    return files(db, {"workspace_id": workspace_id, "review_id": None})


def add_file(db: MongoStore, workspace_id: int, reviewer, *, name: str, data: bytes):
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Files can be up to 4 MB.")
    # Go by what's in the file, not what it's called.
    found = next((kind for start, kind in _SIGNATURES.items() if data.startswith(start)), None)
    if not found:
        raise HTTPException(status_code=422, detail="Choose a PDF, JPG or PNG file.")
    if len(waiting_files(db, workspace_id)) >= MAX_FILES:
        raise HTTPException(status_code=409, detail=f"You can add up to {MAX_FILES} files.")
    content_type, ending = found
    stem = "".join(c for c in name.rsplit(".", 1)[0] if c.isalnum() or c in " -_()").strip()[:80] or "evidence"
    return db.insert("verification_files", {
        "workspace_id": workspace_id, "review_id": None, "name": f"{stem}.{ending}", "content_type": content_type,
        "size": len(data), "data": Binary(data), "uploaded_by_user_id": reviewer.id,
    })


# --- Deciding ---------------------------------------------------------------------------------


def decide(db: MongoStore, workspace, reviewer, *, approve: bool, checks: list[dict], public_note: str | None, private_note: str | None, reason: str | None):
    """Record the decision, attach the evidence to it, and update the badge."""
    now = datetime.utcnow()
    evidence = [item.id for item in waiting_files(db, workspace.id)]
    if approve and not checks:
        raise HTTPException(status_code=422, detail="Tick what you checked, and say what you found.")
    if approve and not evidence:
        raise HTTPException(status_code=422, detail="Add at least one file that shows what you found.")
    if not approve and not reason:
        raise HTTPException(status_code=422, detail="Say why, so they know what to fix.")
    record = workspace.get("verification") or {}
    review = db.insert("verification_reviews", {
        "workspace_id": workspace.id, "decision": VERIFIED if approve else DECLINED,
        "name": workspace.name, "slug": workspace.slug, "school": record.get("school"),
        "checks": checks, "public_note": public_note if approve else None, "private_note": private_note,
        "reason": None if approve else reason, "reviewer_user_id": reviewer.id,
    })
    if evidence:
        db.update_many("verification_files", {"id": {"$in": evidence}}, {"review_id": review.id})
    db.update_one("workspaces", {"id": workspace.id}, {"verification": {
        **record,
        "status": VERIFIED if approve else DECLINED, "reason": None if approve else reason,
        "name": workspace.name, "slug": workspace.slug,
        "checks": [item["kind"] for item in checks] if approve else [], "public_note": public_note if approve else None,
        "reviewed_by_user_id": reviewer.id, "reviewed_at": now,
    }})
    return review


def history(db: MongoStore, workspace_id: int) -> list:
    return db.find_many("verification_reviews", {"workspace_id": workspace_id}, sort=[("id", DESC)])
