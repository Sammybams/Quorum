"""Logging and error monitoring.

- Logs go to stdout (Render keeps them) as `time level logger message`. LOG_LEVEL sets the level
  (default INFO).
- With SENTRY_DSN set, errors and unhandled exceptions are also reported to Sentry, along with a
  sample of request traces (SENTRY_TRACES_SAMPLE_RATE, default 0.1 in production, 1.0 locally)
  and warning/error logs. Without it, nothing is sent anywhere.

What Sentry receives is kept lean on purpose: no request bodies, AI prompts or replies (meeting
transcripts), database query values or local variables, and headers/cookies/query strings have
anything that looks like a token, password or secret filtered out.
"""

from __future__ import annotations

import logging
import os
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("quorum")

_configured = False
# Extra header/cookie/query names to filter, on top of the SDK's own list (auth, token, secret…).
_SCRUB_TERMS = ["x-quorum-client-ip", "proxy", "paystack-signature", "email"]


def is_production() -> bool:
    return bool(os.getenv("RENDER")) or os.getenv("APP_ENV", "").lower() == "production"


def setup(*, force: bool = False, transport=None) -> None:
    """Configure logging, and Sentry when SENTRY_DSN is set. `force`/`transport` are for tests."""
    global _configured
    if _configured and not force:
        return
    _configured = True

    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logger.setLevel(level)

    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return

    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    production = is_production()
    try:
        traces = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1" if production else "1.0"))
    except ValueError:
        traces = 0.1
    extra = {"transport": transport} if transport is not None else {}
    sentry_sdk.init(
        **extra,
        dsn=dsn,
        environment=os.getenv("SENTRY_ENVIRONMENT") or ("production" if production else "development"),
        release=os.getenv("SENTRY_RELEASE") or os.getenv("RENDER_GIT_COMMIT") or None,
        traces_sample_rate=traces,
        integrations=[LoggingIntegration(level=logging.WARNING, event_level=logging.ERROR)],
        before_send=_strip_url_tokens,
        before_send_span=_strip_span_url_tokens,
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "gen_ai": {"inputs": False, "outputs": False},
            "database_query_data": False,
            "stack_frame_variables": False,
            "cookies": {"mode": "denylist", "terms": _SCRUB_TERMS},
            "http_headers": {"request": {"mode": "denylist", "terms": _SCRUB_TERMS}},
            "url_query_params": {"mode": "denylist", "terms": _SCRUB_TERMS},
        },
    )
    logger.info("Sentry error monitoring on (environment=%s, traces=%s)", "production" if production else "development", traces)


def _strip_url_tokens(event, _hint):
    """Report the route template instead of the raw path: invite, reset and RSVP URLs carry tokens."""
    request = event.get("request")
    transaction = event.get("transaction")
    if isinstance(request, dict) and request.get("url") and isinstance(transaction, str) and transaction.startswith("/"):
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(request["url"])
        request["url"] = urlunsplit((parts.scheme, parts.netloc, transaction, "", ""))
    return event


def _strip_span_url_tokens(span, _hint):
    """Same for trace spans: url.path / url.full become the route template."""
    attributes = span.get("attributes") if isinstance(span, dict) else None
    if not isinstance(attributes, dict):
        return span
    route = attributes.get("http.route")
    route = route.get("value") if isinstance(route, dict) else route
    if not isinstance(route, str) or not route.startswith("/"):
        return span
    from urllib.parse import urlsplit, urlunsplit

    for key in ("url.path", "url.full"):
        entry = attributes.get(key)
        value = entry.get("value") if isinstance(entry, dict) else entry
        if not isinstance(value, str):
            continue
        if key == "url.path":
            new = route
        else:
            parts = urlsplit(value)
            new = urlunsplit((parts.scheme, parts.netloc, route, "", ""))
        if isinstance(entry, dict):
            entry["value"] = new
        else:
            attributes[key] = new
    return span


class RequestLogMiddleware:
    """Logs unhandled errors, 5xx responses and slow requests.

    Uses the route template (e.g. /api/v1/invites/{token}/accept), never the raw path, so tokens
    in URLs stay out of the logs.
    """

    def __init__(self, app: ASGIApp, slow_seconds: float | None = None):
        self.app = app
        self.slow_seconds = slow_seconds if slow_seconds is not None else float(os.getenv("SLOW_REQUEST_SECONDS", "10"))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = {"code": 500}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("Unhandled error on %s %s", scope.get("method"), _route(scope))
            raise
        duration = time.perf_counter() - started
        if status["code"] >= 500:
            logger.error("%s %s returned %s in %.2fs", scope.get("method"), _route(scope), status["code"], duration)
        elif duration >= self.slow_seconds:
            logger.warning("Slow request: %s %s took %.1fs (status %s)", scope.get("method"), _route(scope), duration, status["code"])


def _route(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    return "(unmatched route)"
