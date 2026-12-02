"""Logging and Sentry: errors are reported, and private data stays out."""

import json
import logging

import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from app import observability
from app.observability import RequestLogMiddleware


def small_app(slow_seconds=10.0):
    app = FastAPI()
    app.add_middleware(RequestLogMiddleware, slow_seconds=slow_seconds)

    @app.post("/invites/{token}/accept")
    def boom(token: str):
        raise RuntimeError("database fell over")

    @app.get("/down")
    def down():
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "busy"}, status_code=503)

    @app.get("/ok")
    def ok():
        return {"ok": True}

    return app


def test_unhandled_error_logged_by_route_template_not_token(caplog):
    client = TestClient(small_app(), raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="quorum"):
        r = client.post("/invites/SECRET-INVITE-TOKEN/accept")
    assert r.status_code == 500
    text = caplog.text
    assert "Unhandled error on POST /invites/{token}/accept" in text
    assert "database fell over" in text  # traceback included
    assert "SECRET-INVITE-TOKEN" not in text


def test_5xx_and_slow_requests_logged(caplog):
    client = TestClient(small_app(slow_seconds=0))
    with caplog.at_level(logging.WARNING, logger="quorum"):
        client.get("/down")
        client.get("/ok")
    assert "GET /down returned 503" in caplog.text
    assert "Slow request: GET /ok" in caplog.text


def test_no_sentry_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    observability.setup(force=True)
    assert not sentry_sdk.get_client().is_active()


class CapturingTransport(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)


@pytest.fixture
def sentry_capture(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "1.0")  # traces too, so spans are checked
    transport = CapturingTransport()
    observability.setup(force=True, transport=transport)
    yield transport
    sentry_sdk.init()  # back to no client


def _payloads(transport):
    sentry_sdk.flush()
    out = []
    for envelope in transport.envelopes:
        for item in envelope.items:
            out.append(item.payload.get_bytes().decode("utf-8", "replace"))
    return "\n".join(out)


def test_sentry_reports_errors_without_private_data(sentry_capture):
    client = TestClient(small_app(), raise_server_exceptions=False)
    client.post(
        "/invites/SECRET-INVITE-TOKEN/accept?email=pat@example.com",
        json={"password": "hunter2-pw", "transcript": "Ada said the budget is private"},
        headers={
            "Authorization": "Bearer ACCESS-TOKEN-VALUE",
            "X-Quorum-Proxy-Secret": "PROXY-SECRET-VALUE",
            "X-Quorum-Client-IP": "203.0.113.9",
            "Cookie": "quorum_access_token=COOKIE-TOKEN-VALUE",
            "User-Agent": "ua-test",
        },
    )
    sent = _payloads(sentry_capture)
    assert "database fell over" in sent, "the error should reach Sentry"
    assert "/invites/{token}/accept" in sent and "ua-test" in sent, "request details should be attached (filtered)"
    for private in [
        "SECRET-INVITE-TOKEN",
        "hunter2-pw",
        "Ada said the budget",
        "ACCESS-TOKEN-VALUE",
        "PROXY-SECRET-VALUE",
        "COOKIE-TOKEN-VALUE",
        "203.0.113.9",
        "pat@example.com",
    ]:
        assert private not in sent, f"{private!r} leaked to Sentry"


def test_sentry_gets_error_logs(sentry_capture):
    logging.getLogger("app.email").error("Sending email failed (smtp): connection refused")
    sent = _payloads(sentry_capture)
    assert "Sending email failed" in sent
    json.dumps(sent)  # serialisable
