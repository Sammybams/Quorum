"""The dues page reads a summary, a per-cycle roster and paged payments instead of every record."""

import pytest

from app.database import store
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def dues(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": pw("owner")})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=h).json()["id"]
    members = []
    for i in range(29):  # plus the owner: 30 members
        r = client.post(P + f"/workspaces/{wid}/members", headers=h,
                        json={"full_name": f"Member {i:02d}", "email": f"m{i}@x.com", "role": "core_member"})
        members.append(r.json()["id"])
    levy = client.post(P + f"/workspaces/{wid}/dues-cycles", headers=h, json={"name": "2026 Levy", "amount": 1000}).json()
    other = client.post(P + f"/workspaces/{wid}/dues-cycles", headers=h, json={"name": "Old Levy", "amount": 500}).json()

    def pay(cycle, member, mark_paid=True):
        r = client.post(P + f"/workspaces/{wid}/dues-cycles/{cycle['id']}/payments/manual", headers=h,
                        json={"member_id": member, "method": "cash", "mark_paid": mark_paid})
        assert r.status_code == 201, r.text
        return r.json()

    for member in members[:10]:
        pay(levy, member)
    pay(levy, members[0])  # a second payment from the same member counts once
    pending = [pay(levy, member, mark_paid=False) for member in members[10:14]]
    pay(levy, members[1], mark_paid=False)  # pending on top of paid still reads as paid
    pay(other, members[20])
    return client, wid, h, members, levy, other, pending


def test_summary(dues):
    client, wid, h, members, levy, other, pending = dues
    summary = client.get(P + f"/workspaces/{wid}/dues-cycles/summary", headers=h).json()
    assert summary["member_count"] == 30
    assert summary["total_collected"] == 11 * 1000 + 500
    assert summary["paid_payments"] == 12 and summary["pending_payments"] == 5
    by_cycle = {row["cycle_id"]: row for row in summary["cycles"]}
    assert by_cycle[levy["id"]] == {"cycle_id": levy["id"], "paid_members": 10, "pending_members": 4,
                                    "collected": 11000.0, "expected": 30000.0}
    assert by_cycle[other["id"]]["paid_members"] == 1


def test_roster_orders_filters_and_pages(dues):
    client, wid, h, members, levy, other, pending = dues
    base = P + f"/workspaces/{wid}/dues-cycles/{levy['id']}/roster"
    everyone = client.get(base, headers=h).json()
    assert everyone["counts"] == {"all": 30, "paid": 10, "pending": 4, "unpaid": 16}
    statuses = [row["status"] for row in everyone["items"]]
    assert statuses == ["unpaid"] * 16 + ["pending"] * 4 + ["paid"] * 10

    # Pages that straddle the unpaid/pending/paid boundaries add up to the same list.
    stitched = []
    for offset in range(0, 30, 7):
        stitched += client.get(base + f"?limit=7&offset={offset}", headers=h).json()["items"]
    assert [row["member_id"] for row in stitched] == [row["member_id"] for row in everyone["items"]]

    waiting = client.get(base + "?status=pending", headers=h).json()
    assert waiting["total"] == 4 and waiting["counts"]["all"] == 30
    assert {row["pending_payment_id"] for row in waiting["items"]} == {p["id"] for p in pending}

    found = client.get(base + "?q=member 0", headers=h).json()
    assert found["counts"] == {"all": 10, "paid": 10, "pending": 0, "unpaid": 0}
    assert client.get(base + "?status=late", headers=h).status_code == 422
    assert client.get(P + f"/workspaces/{wid}/dues-cycles/9999/roster", headers=h).status_code == 404


def test_a_roster_click_makes_few_trips_to_the_database(dues, monkeypatch):
    """Every trip adds up when the database is far away: it used to take about 17, and three seconds."""
    client, wid, h, members, levy, other, pending = dues
    trips = []
    for name in ("find", "count_documents", "distinct", "aggregate"):
        real = getattr(type(store.collection("users")), name)
        monkeypatch.setattr(type(store.collection("users")), name, lambda *a, _real=real, _name=name, **k: trips.append(_name) or _real(*a, **k))
    r = client.get(P + f"/workspaces/{wid}/dues-cycles/{levy['id']}/roster?status=paid", headers=h)
    assert r.status_code == 200 and len(r.json()["items"]) == 10
    assert len(trips) <= 9, trips


def test_roster_hides_emails_without_member_access(dues):
    client, wid, h, members, levy, other, pending = dues
    role = store.find_one("roles", {"workspace_id": wid, "key": "owner"})
    role["permissions"] = [p for p in role["permissions"] if p != "members.view"]
    store.save("roles", role)
    rows = client.get(P + f"/workspaces/{wid}/dues-cycles/{levy['id']}/roster", headers=h).json()["items"]
    assert rows and all(row["email"] is None for row in rows)


def test_payments_are_paged_and_filtered(dues):
    client, wid, h, members, levy, other, pending = dues
    base = P + f"/workspaces/{wid}/dues-payments"
    page = client.get(base + "?limit=5", headers=h).json()
    assert page["total"] == 17 and len(page["items"]) == 5 and page["items"][0]["member_name"]
    assert client.get(base + f"?cycle_id={other['id']}", headers=h).json()["total"] == 1
    assert client.get(base + "?status=pending", headers=h).json()["total"] == 5
    assert client.get(base + "?status=paid", headers=h).json()["total"] == 12


def test_dues_can_be_edited_closed_and_reopened(dues):
    client, wid, h, members, levy, other, pending = dues
    base = P + f"/workspaces/{wid}/dues-cycles"
    r = client.patch(f"{base}/{levy['id']}", headers=h, json={"name": "2026 Session Dues", "deadline": "2027-02-01"})
    assert r.status_code == 200 and (r.json()["name"], r.json()["deadline"], r.json()["amount"]) == ("2026 Session Dues", "2027-02-01", 1000)
    assert client.patch(f"{base}/{levy['id']}", headers=h, json={"deadline": None}).json()["deadline"] is None
    assert client.patch(f"{base}/{levy['id']}", headers=h, json={"deadline": "soon"}).status_code == 422
    assert client.patch(f"{base}/9999", headers=h, json={"name": "Nope"}).status_code == 404

    # The amount is fixed once money is recorded; sending the same amount back is fine.
    assert client.patch(f"{base}/{levy['id']}", headers=h, json={"amount": 2000}).status_code == 409
    assert client.patch(f"{base}/{levy['id']}", headers=h, json={"amount": 1000, "name": "Levy"}).status_code == 200
    fresh = client.post(base, headers=h, json={"name": "Typo", "amount": 100}).json()
    assert client.patch(f"{base}/{fresh['id']}", headers=h, json={"amount": 1500}).json()["amount"] == 1500

    # Closing one leaves the others open, and stops online payment only.
    closed = client.patch(f"{base}/{levy['id']}", headers=h, json={"closed": True}).json()
    assert closed["closed_at"]
    assert {c["id"]: bool(c["closed_at"]) for c in client.get(base, headers=h).json()} == {levy["id"]: True, other["id"]: False, fresh["id"]: False}
    page = client.get(P + f"/public/w/acme/dues/{levy['id']}").json()
    assert page["closed"] is True and page["online_payments"] is False
    pay = client.post(P + f"/public/w/acme/dues/{levy['id']}/checkout", json={"email": "m20@x.com"})
    assert pay.status_code == 409 and "closed" in pay.json()["detail"]
    assert client.post(f"{base}/{levy['id']}/payments/checkout", headers=h, json={"member_id": members[20]}).status_code == 409
    cash = client.post(f"{base}/{levy['id']}/payments/manual", headers=h, json={"member_id": members[20], "method": "cash", "mark_paid": True})
    assert cash.status_code == 201
    assert client.patch(f"{base}/{levy['id']}", headers=h, json={"closed": False}).json()["closed_at"] is None


def test_only_people_who_set_up_dues_can_edit_them(dues):
    client, wid, h, members, levy, other, pending = dues
    role = store.find_one("roles", {"workspace_id": wid, "key": "owner"})
    role["permissions"] = [p for p in role["permissions"] if p != "dues.manage"]
    store.save("roles", role)
    assert client.patch(P + f"/workspaces/{wid}/dues-cycles/{levy['id']}", headers=h, json={"closed": True}).status_code == 403
