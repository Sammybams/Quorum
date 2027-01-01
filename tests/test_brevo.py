"""Sending Quorum's own emails through Brevo."""

import base64
import io
import json
from urllib.error import HTTPError

import pytest

from app import email
from app.email import email_configured, send_invitation_email, send_password_reset_email


@pytest.fixture
def brevo(monkeypatch):
    sent = []
    monkeypatch.setenv("BREVO_API_KEY", "pretend-key\n")
    monkeypatch.setenv("EMAIL_FROM", "hello@quorum.example")
    monkeypatch.setattr(email, "urlopen", lambda request, timeout: sent.append(request) or io.BytesIO(b'{"messageId": "1"}'))
    monkeypatch.setattr(email.smtplib, "SMTP", lambda *a, **k: pytest.fail("used a mail port"))
    return sent


def invite(**extra):
    return send_invitation_email(to_email="ada@x.com", workspace_name="Acme", role_name="Member", token="t0k", **extra)


def test_it_needs_a_key_and_an_address_to_send_from(monkeypatch):
    assert not email_configured()
    monkeypatch.setenv("BREVO_API_KEY", "pretend-key")
    assert not email_configured()
    monkeypatch.setenv("EMAIL_FROM", "hello@quorum.example")
    assert email_configured()


def test_emails_go_out_over_the_web_even_when_smtp_is_also_set(brevo, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    result = send_password_reset_email(to_email="ada@x.com", full_name="Ada", token="t0k")
    assert (result.status, result.provider, result.sender) == ("sent", "brevo", "hello@quorum.example")
    request = brevo[0]
    body = json.loads(request.data)
    assert request.full_url == "https://api.brevo.com/v3/smtp/email" and request.get_method() == "POST"
    assert request.get_header("Api-key") == "pretend-key"
    assert body["sender"] == {"email": "hello@quorum.example", "name": "Quorum"}
    assert body["to"] == [{"email": "ada@x.com"}]
    assert body["replyTo"]["email"] == "hello@quorum.example"
    assert "/reset-password/t0k" in body["textContent"] and "/reset-password/t0k" in body["htmlContent"]
    assert "attachment" not in body


def test_replies_go_to_the_person_when_there_is_one(brevo):
    invite(reply_to="boss@acme.example")
    assert json.loads(brevo[0].data)["replyTo"] == {"email": "boss@acme.example"}


def test_what_people_type_is_never_read_as_a_brevo_template(brevo):
    invite(note="Hi {{ contact.EMAIL }} {% if x %}")
    sent = brevo[0].data.decode()
    assert "{{" not in sent and "{%" not in sent


def test_calendar_files_are_attached(brevo):
    def build(from_email, from_name):
        message = email.build_invitation_email(to_email="ada@x.com", workspace_name="Acme", role_name="Member", token="t", from_email=from_email, from_name=from_name)
        message.add_attachment(b"BEGIN:VCALENDAR", maintype="text", subtype="calendar", filename="meeting.ics")
        return message

    assert email._send(build).status == "sent"
    body = json.loads(brevo[0].data)
    assert body["attachment"] == [{"name": "meeting.ics", "content": base64.b64encode(b"BEGIN:VCALENDAR").decode()}]
    assert body["htmlContent"] and body["textContent"]


def test_a_refusal_says_why_and_never_shows_the_key(brevo, monkeypatch, caplog):
    def refuse(request, timeout):
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"code": "unauthorized", "message": "IP not authorized"}'))

    monkeypatch.setattr(email, "urlopen", refuse)
    result = invite()
    assert result.status == "failed" and result.error == "Brevo refused it (401): IP not authorized"
    assert "pretend-key" not in caplog.text + result.error
