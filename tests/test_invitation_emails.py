"""Invitation emails go out after the request returns, and the result is recorded on the invitation."""

from datetime import datetime, timedelta

import pytest

from app import jobs
from app.database import store
from app.email import EmailResult
from app.routers import invitations as invitations_router
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def ws(client, payments_closed):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": pw("owner")})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=h).json()["id"]
    role_id = client.get(P + f"/workspaces/{wid}/roles", headers=h).json()[0]["id"]
    return client, wid, h, role_id


def test_invitation_replies_before_the_email_is_sent(ws, monkeypatch):
    client, wid, h, role_id = ws
    queued = []
    monkeypatch.setattr(invitations_router, "run_in_background", lambda name, fn, *args: queued.append((fn, args)))
    monkeypatch.setattr(invitations_router, "send_invitation_email",
                        lambda **kw: EmailResult(status="sent", provider="smtp", sender="hello@quorum.test"))

    r = client.post(P + f"/workspaces/{wid}/invitations", headers=h, json={"email": "Pat@X.com", "role_id": role_id})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["email_delivery_status"] == "sending" and len(queued) == 1

    fn, args = queued[0]
    fn(*args)  # the background job runs
    after = client.get(P + f"/workspaces/{wid}/invitations/{inv['id']}", headers=h).json()
    assert after["email_delivery_status"] == "sent"
    assert after["email_delivery_sender"] == "hello@quorum.test"


def test_failed_or_crashed_sends_are_recorded(ws, monkeypatch):
    client, wid, h, role_id = ws
    assert jobs.INLINE  # the job runs inside the request in tests

    monkeypatch.setattr(invitations_router, "send_invitation_email",
                        lambda **kw: EmailResult(status="failed", provider="smtp", error="mailbox unavailable"))
    inv = client.post(P + f"/workspaces/{wid}/invitations", headers=h, json={"email": "a@x.com", "role_id": role_id}).json()
    assert client.get(P + f"/workspaces/{wid}/invitations/{inv['id']}", headers=h).json()["email_delivery_status"] == "failed"
    assert store.find_by_id("invitations", inv["id"]).get("email_delivery_error") == "mailbox unavailable"

    def boom(**kw):
        raise OSError("connection reset")
    monkeypatch.setattr(invitations_router, "send_invitation_email", boom)
    inv = client.post(P + f"/workspaces/{wid}/invitations", headers=h, json={"email": "b@x.com", "role_id": role_id}).json()
    assert client.get(P + f"/workspaces/{wid}/invitations/{inv['id']}", headers=h).json()["email_delivery_status"] == "failed"


def test_a_send_cut_off_by_a_restart_reads_as_failed(ws, monkeypatch):
    client, wid, h, role_id = ws
    monkeypatch.setattr(invitations_router, "run_in_background", lambda *a, **k: None)  # never runs
    inv = client.post(P + f"/workspaces/{wid}/invitations", headers=h, json={"email": "c@x.com", "role_id": role_id}).json()
    url = P + f"/workspaces/{wid}/invitations/{inv['id']}"
    assert client.get(url, headers=h).json()["email_delivery_status"] == "sending"

    store.update_one("invitations", {"id": inv["id"]}, {"email_sending_started_at": datetime.utcnow() - timedelta(hours=1)})
    assert client.get(url, headers=h).json()["email_delivery_status"] == "failed"
    listed = client.get(P + f"/workspaces/{wid}/invitations?status=pending", headers=h).json()["items"]
    assert [i["email_delivery_status"] for i in listed] == ["failed"]


def test_invitations_from_other_workspaces_are_hidden(ws):
    client, wid, h, role_id = ws
    inv = client.post(P + f"/workspaces/{wid}/invitations", headers=h, json={"email": "d@x.com", "role_id": role_id}).json()
    assert client.get(P + f"/workspaces/{wid + 999}/invitations/{inv['id']}", headers=h).status_code in (403, 404)
    assert client.get(P + f"/workspaces/{wid}/invitations/{inv['id'] + 999}", headers=h).status_code == 404
