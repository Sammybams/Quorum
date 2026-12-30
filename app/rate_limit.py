"""Small in-process rate limiter.

Fixed windows per key, kept in memory. That is enough to stop password guessing, email
bombing and form spam on a single Render instance; with several worker processes each
keeps its own counts, so the effective limit is (limit x workers). Move the counters to
Redis or MongoDB if Quorum ever runs on many instances.

Usage:
    enforce(request, "login-ip", limit=10, window=900)              # per client IP
    enforce(request, "login-email", limit=5, window=900, key=email) # per account
"""

from __future__ import annotations

import hmac
import math
import os
import threading
import time

from fastapi import HTTPException, Request

_lock = threading.Lock()
_buckets: dict[tuple[str, str], tuple[float, int]] = {}  # (scope, key) -> (window_start, count)
_last_sweep = 0.0
_ENABLED = os.getenv("RATE_LIMITS", "on").strip().lower() not in {"off", "0", "false"}
# Shared with the Next.js frontend, whose /api/backend proxy reports each visitor's IP.
_PROXY_SECRET = os.getenv("INTERNAL_PROXY_SECRET", "")


class RateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"Rate limited; retry after {retry_after}s")
        self.retry_after = retry_after


def client_ip(request: Request) -> str:
    """The caller's IP.

    Calls from the Quorum frontend's proxy carry the visitor's IP in X-Quorum-Client-IP, trusted
    only alongside the shared INTERNAL_PROXY_SECRET (otherwise every visitor would share the
    frontend's IP).

    Render's edge runs on Cloudflare, which sets CF-Connecting-IP / True-Client-IP itself
    (a client can't override them). Otherwise use the last X-Forwarded-For entry, the one
    the nearest proxy added; earlier entries can be forged by the client.
    """
    if _PROXY_SECRET:
        sent = request.headers.get("x-quorum-proxy-secret", "")
        forwarded_for = request.headers.get("x-quorum-client-ip", "").strip()
        if forwarded_for and hmac.compare_digest(sent.encode(), _PROXY_SECRET.encode()):
            return forwarded_for
    for header in ("cf-connecting-ip", "true-client-ip"):
        value = request.headers.get(header, "").strip()
        if value:
            return value
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


def hit(scope: str, key: str, limit: int, window: int) -> None:
    """Count one use of `key` in `scope`; raise RateLimited past `limit` per `window` seconds."""
    if not _ENABLED:
        return
    now = time.monotonic()
    with _lock:
        _sweep(now)
        start, count = _buckets.get((scope, key), (now, 0))
        if now - start >= window:
            start, count = now, 0
        if count >= limit:
            raise RateLimited(max(1, math.ceil(window - (now - start))))
        _buckets[(scope, key)] = (start, count + 1)


def enforce(request: Request, scope: str, *, limit: int, window: int, key: str | None = None, message: str | None = None) -> None:
    """`hit` for a route: turns a breach into a 429 with Retry-After and a readable message."""
    try:
        hit(scope, key if key is not None else client_ip(request), limit, window)
    except RateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail=message or f"Too many attempts. Try again in {wait_text(exc.retry_after)}.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


def limit_password_tries(request: Request, email: str) -> None:
    """One shared count for every page where a signed-out person can type an account's password.

    Tight per account and network, so a stranger guessing can't lock the real person out; looser across
    all networks, to stop many computers guessing the same account.
    """
    key = f"{email}|{client_ip(request)}"
    message = "Too many sign-in attempts for this account. Wait 15 minutes or reset your password."
    enforce(request, "login-email-ip", limit=8, window=900, key=key, message=message)
    enforce(request, "login-email-ip-day", limit=40, window=86_400, key=key,
            message="Too many sign-in attempts for this account today. Try again tomorrow or reset your password.")
    enforce(request, "login-email", limit=50, window=900, key=email, message=message)


def limit_code_tries(request: Request, user_id: int, *, guessable: bool) -> None:
    """One shared count for every place a two-step sign-in code can be typed.

    Six digits can be guessed with enough tries, so those are capped per account across all networks.
    That could keep the real person out while someone else is guessing, so recovery codes, which are far
    too long to guess, only count per network and always give them a way in.
    """
    kind = "app" if guessable else "recovery"
    message = "Too many codes tried. Wait 15 minutes, or use a recovery code." if guessable else "Too many codes tried. Wait 15 minutes."
    enforce(request, f"code-{kind}-ip", limit=8, window=900, key=f"{user_id}|{client_ip(request)}", message=message)
    if guessable:
        enforce(request, "code-app", limit=20, window=3600, key=str(user_id),
                message="Too many codes tried for this account. Try again in an hour, or use a recovery code.")
        enforce(request, "code-app-day", limit=60, window=86_400, key=str(user_id),
                message="Too many codes tried for this account today. Try again tomorrow, or use a recovery code.")


def wait_text(seconds: int) -> str:
    if seconds < 90:
        return "a minute"
    minutes = math.ceil(seconds / 60)
    if minutes < 90:
        return f"{minutes} minutes"
    hours = math.ceil(minutes / 60)
    return f"{hours} hours"


def reset() -> None:
    """Clear all counters (tests)."""
    with _lock:
        _buckets.clear()


def _sweep(now: float) -> None:
    # Drop buckets idle for over a day so memory stays bounded. Called with the lock held.
    global _last_sweep
    if now - _last_sweep < 300:
        return
    _last_sweep = now
    for bucket_key, (start, _count) in list(_buckets.items()):
        if now - start >= 86_400:
            del _buckets[bucket_key]
