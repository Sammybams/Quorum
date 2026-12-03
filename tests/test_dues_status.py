"""A member's dues status follows the current (newest) cycle instead of a flag that never resets."""

import time

import pytest

from app.database import store
from app.routers.announcements import _eligible_members
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def ws(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": pw("owner")})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=h).json()["id"]
    ids = {}
    for name in ("Ada", "Bayo", "Chika"):
        r = client.post(P + f"/workspaces/{wid}/members", headers=h,
                        json={"full_name": f"{name} Member", "email": f"{name.lower()}@x.com", "role": "core_member"})
        ids[name] = r.json()["id"]

    def statuses():
        items = client.get(P + f"/workspaces/{wid}/members", headers=h).json()["items"]
        return {m["full_name"].split()[0]: m["dues_status"] for m in items}

    def dashboard():
        return client.get(P + "/workspaces/slug/acme/overview", headers=h).json()["counts"]

    def new_cycle(name):
        time.sleep(0.01)  # created_at decides which cycle is current
        return client.post(P + f"/workspaces/{wid}/dues-cycles", headers=h, json={"name": name, "amount": 1000}).json()

    def pay(cycle, member, mark_paid=True):
        r = client.post(P + f"/workspaces/{wid}/dues-cycles/{cycle['id']}/payments/manual", headers=h,
                        json={"member_id": ids[member], "method": "cash", "mark_paid": mark_paid})
        assert r.status_code == 201, r.text

    return client, wid, h, ids, statuses, dashboard, new_cycle, pay


def test_status_follows_the_current_cycle(ws):
    client, wid, h, ids, statuses, dashboard, new_cycle, pay = ws
    # The workspace creator used to be stored as "paid" from day one.
    assert set(statuses().values()) == {"none"}
    assert dashboard()["paid_members"] == 0

    first = new_cycle("2025 Levy")
    pay(first, "Ada")
    pay(first, "Bayo", mark_paid=False)
    assert statuses() == {"Owner": "unpaid", "Ada": "paid", "Bayo": "pending", "Chika": "unpaid"}
    counts = dashboard()
    assert counts["paid_members"] == 1 and counts["pending_members"] == 3

    # A new session starts: last year's payment no longer counts.
    second = new_cycle("2026 Levy")
    assert statuses() == {"Owner": "unpaid", "Ada": "unpaid", "Bayo": "unpaid", "Chika": "unpaid"}
    assert dashboard()["paid_members"] == 0

    pay(second, "Chika")
    assert statuses()["Chika"] == "paid" and dashboard()["paid_members"] == 1

    csv = client.get(P + f"/workspaces/{wid}/members/export", headers=h).text
    assert "Chika Member,,Core Member,Paid," in csv and "Ada Member,,Core Member,Not paid," in csv


def test_confirming_a_pending_payment_marks_paid(ws):
    client, wid, h, ids, statuses, dashboard, new_cycle, pay = ws
    cycle = new_cycle("Levy")
    pay(cycle, "Bayo", mark_paid=False)
    payment = client.get(P + f"/workspaces/{wid}/dues-payments", headers=h).json()["items"][0]
    client.post(P + f"/workspaces/{wid}/dues-payments/{payment['id']}/confirm", headers=h)
    assert statuses()["Bayo"] == "paid"


def test_dues_audiences_follow_the_current_cycle(ws):
    client, wid, h, ids, statuses, dashboard, new_cycle, pay = ws

    def audience(kind):
        members = _eligible_members(store, wid, {"audience": kind})
        return {m.id for m in members}

    assert audience("paid_members") == set() and audience("dues_defaulters") == set()  # no cycle yet
    first = new_cycle("2025 Levy")
    pay(first, "Ada")
    second = new_cycle("2026 Levy")
    pay(second, "Bayo")
    pay(second, "Chika", mark_paid=False)
    assert audience("paid_members") == {ids["Bayo"]}
    assert ids["Ada"] in audience("dues_defaulters") and ids["Chika"] in audience("dues_defaulters")
    assert ids["Bayo"] not in audience("dues_defaulters")
