"""Two-step sign-in: a 6-digit code from an authenticator app, on top of the password (TOTP, RFC 6238).

Kept in its own collection, one record per person, so saving a user can never undo a used code:
    secret_encrypted   what the app and Quorum share to make codes; encrypted like Google tokens
    pending_*          a new secret waiting for its first code; the old state applies until then
    last_step          the newest 30-second step a code was accepted for; it and older ones are refused
    recovery_hashes    one-time codes for a lost phone; long and random, so a plain hash is enough
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

from fastapi import HTTPException, Request

from . import payments
from .database import MongoStore
from .email import send_two_step_email
from .jobs import run_in_background
from .rate_limit import limit_code_tries
from .utils.secret_box import decrypt_secret, encrypt_secret

STEP_SECONDS = 30
DRIFT_STEPS = 1  # phones a little fast or slow still work
RECOVERY_CODES = 10
SETUP_MINUTES = 15
# Whoever has one of these can move money, or hand over the power to.
SENSITIVE = {"billing.manage", "ownership.transfer"}

ASK = "Enter the 6-digit code from your authenticator app."
WRONG = "That code isn't right, or it was already used. Wait for a new one and try again."
TURN_ON_FIRST = "Turn on two-step sign-in for your account first. You'll find it in your profile menu."


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def app_link(secret: str, email: str) -> str:
    """What the QR code holds. The page draws it, so the secret never goes to another service."""
    return f"otpauth://totp/{quote(f'Quorum:{email}')}?{urlencode({'secret': secret, 'issuer': 'Quorum'})}"


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    start = digest[-1] & 15
    return f"{(int.from_bytes(digest[start:start + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def _clean(code: str | None) -> str:
    return re.sub(r"[\s-]", "", code or "").upper()


def _is_app_code(code: str) -> bool:
    return re.fullmatch(r"[0-9]{6}", code) is not None


def _matching_step(secret: str | None, code: str) -> int | None:
    """The step this code belongs to, if it is current."""
    if not secret or not _is_app_code(code):
        return None
    now = int(time.time()) // STEP_SECONDS
    return next((step for step in range(now - DRIFT_STEPS, now + DRIFT_STEPS + 1) if hmac.compare_digest(code_at(secret, step), code)), None)


def _hash(recovery_code: str) -> str:
    return hashlib.sha256(recovery_code.encode()).hexdigest()


def _new_recovery_codes() -> list[str]:
    """80 random bits each, shown as XXXX-XXXX-XXXX-XXXX."""
    raw = (base64.b32encode(secrets.token_bytes(10)).decode() for _ in range(RECOVERY_CODES))
    return ["-".join(code[i:i + 4] for i in range(0, 16, 4)) for code in raw]


def find(db: MongoStore, user_id: int):
    """This person's record when two-step sign-in is on, else None."""
    return db.find_one("two_step", {"user_id": user_id, "enabled": True})


def is_demo_user(db: MongoStore, user_id: int) -> bool:
    return db.find_one("workspace_members", {"user_id": user_id, "is_demo": True}) is not None


def is_required(db: MongoStore, user_id: int) -> bool:
    if not payments.online_payments_enabled():
        return False
    role_ids = [m.role_id for m in db.find_many("workspace_members", {"user_id": user_id, "status": "active"})]
    return db.find_one("roles", {"id": {"$in": role_ids}, "permissions": {"$in": sorted(SENSITIVE)}}) is not None


def check_code(request: Request, db: MongoStore, user, code: str | None, *, allow_recovery: bool = False) -> None:
    """Accept a code once, or raise. The database decides who used it first, so two copies sent together can't both pass."""
    code = _clean(code)
    if not code:
        raise HTTPException(status_code=403, detail=ASK)
    limit_code_tries(request, user.id, guessable=_is_app_code(code))
    record = find(db, user.id)
    if record is None:
        raise HTTPException(status_code=403, detail=WRONG)
    mine = {"user_id": user.id, "enabled": True}
    if _is_app_code(code):
        step = _matching_step(decrypt_secret(record.secret_encrypted), code)
        if step is not None:
            used = db.collection("two_step").update_one(
                {**mine, "secret_encrypted": record.secret_encrypted, "last_step": {"$lt": step}}, {"$set": {"last_step": step}}
            )
            if used.modified_count == 1:
                return
    elif allow_recovery:
        digest = _hash(code)
        used = db.collection("two_step").update_one({**mine, "recovery_hashes": digest}, {"$pull": {"recovery_hashes": digest}})
        if used.modified_count == 1:
            left = sum(item != digest for item in record.recovery_hashes)
            tell(user, f"A recovery code was used on your account. You have {left} left.")
            return
    raise HTTPException(status_code=403, detail=WRONG)


def needs_code(request: Request, db: MongoStore, user, code: str | None) -> bool:
    """The second step of signing in, once the password is right. True means: ask for a code, and issue nothing yet."""
    if find(db, user.id) is None:
        return False
    if not _clean(code):
        return True
    check_code(request, db, user, code, allow_recovery=True)
    return False


def asks_for_code(db: MongoStore, user_id: int) -> bool:
    """Whether money and ownership changes need a code from this person."""
    return payments.online_payments_enabled() or find(db, user_id) is not None


def require_set_up(db: MongoStore, user_id: int) -> None:
    """For money and ownership changes, where the caller already has the permission."""
    if payments.online_payments_enabled() and find(db, user_id) is None:
        raise HTTPException(status_code=403, detail=TURN_ON_FIRST)


def confirm(request: Request, db: MongoStore, user, code: str | None) -> None:
    """A fresh app code before moving money or ownership. Without two-step sign-in, only allowed while there's no money."""
    require_set_up(db, user.id)
    if find(db, user.id) is not None:
        check_code(request, db, user, code)


def is_sensitive(*roles) -> bool:
    return any(role is not None and SENSITIVE & set(role.permissions) for role in roles)


def confirm_grant(request: Request, db: MongoStore, user_id: int, code: str | None, *roles) -> None:
    """The same check before giving anyone a role that controls money or ownership. Otherwise an open session
    could make an accomplice an owner, and they would pass every later check with their own phone."""
    if is_sensitive(*roles):
        confirm(request, db, db.find_by_id("users", user_id), code)


def begin(db: MongoStore, user) -> str:
    secret = new_secret()
    pending = {"pending_secret_encrypted": encrypt_secret(secret), "pending_until": datetime.utcnow() + timedelta(minutes=SETUP_MINUTES)}
    db.collection("two_step").update_one(
        {"user_id": user.id},
        {"$set": pending, "$setOnInsert": {"id": db.next_id("two_step"), "enabled": False, "created_at": datetime.utcnow()}},
        upsert=True,
    )
    return secret


def turn_on(request: Request, db: MongoStore, user, code: str) -> list[str]:
    """Finish setting up, once a code proves the app works. Returns the recovery codes, shown only now."""
    code = _clean(code)
    limit_code_tries(request, user.id, guessable=True)
    record = db.find_one("two_step", {"user_id": user.id, "enabled": False})
    if not record or not record.get("pending_until") or record.pending_until < datetime.utcnow():
        raise HTTPException(status_code=409, detail="This took too long, or it's already on. Start again.")
    step = _matching_step(decrypt_secret(record.pending_secret_encrypted), code)
    if step is None:
        raise HTTPException(status_code=403, detail="That code isn't right. Check that the app shows Quorum, then enter the newest code.")
    codes = _new_recovery_codes()
    changed = db.collection("two_step").update_one(
        {"user_id": user.id, "enabled": False, "pending_secret_encrypted": record.pending_secret_encrypted},
        {
            "$set": {
                "enabled": True,
                "secret_encrypted": record.pending_secret_encrypted,
                "last_step": step,
                "recovery_hashes": [_hash(_clean(item)) for item in codes],
                "enabled_at": datetime.utcnow(),
            },
            "$unset": {"pending_secret_encrypted": "", "pending_until": ""},
        },
    )
    if changed.modified_count != 1:
        raise HTTPException(status_code=409, detail="This took too long, or it's already on. Start again.")
    tell(user, "Two-step sign-in was turned on for your account.")
    return codes


def replace_recovery_codes(db: MongoStore, user) -> list[str]:
    codes = _new_recovery_codes()
    db.update_one("two_step", {"user_id": user.id, "enabled": True}, {"recovery_hashes": [_hash(_clean(item)) for item in codes]})
    tell(user, "New recovery codes were made for your account. The old ones no longer work.")
    return codes


def turn_off(db: MongoStore, user) -> None:
    db.delete_many("two_step", {"user_id": user.id})
    tell(user, "Two-step sign-in was turned off for your account.")


def tell(user, what: str) -> None:
    run_in_background("two-step-email", send_two_step_email, to_email=user.email, full_name=user.full_name, what=what)
