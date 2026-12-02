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
