"""The remaining workspace lists come back a page at a time, like members and meetings."""

from datetime import datetime, timedelta

import pytest

from app.database import store
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def ws(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": pw("owner")})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=h).json()["id"]
    return client, wid, h


def clone(collection, template_id, n, **fields):
    """Make n-1 more copies of a record the API created, so every field the API needs is present."""
    template = store.find_one(collection, {"id": template_id})
    now = datetime.utcnow()
    for i in range(1, n):
        doc = {k: v for k, v in template.items() if k not in {"_id", "id", "created_at"}}
        doc.update({k: (v(i) if callable(v) else v) for k, v in fields.items()})
        doc = store.insert(collection, doc)
        doc["created_at"] = now - timedelta(seconds=i)
        store.save(collection, doc)


def pages_cover_everything(client, h, url, total):
    first = client.get(url, headers=h).json()
    assert first["total"] == total and first["limit"] == 50 and len(first["items"]) == min(50, total), first
    rest = client.get(url + ("&" if "?" in url else "?") + "offset=50", headers=h).json()
    ids = [x["id"] for x in first["items"]] + [x["id"] for x in rest["items"]]
    assert len(ids) == len(set(ids)) == total


def test_workspace_lists_are_paged(ws):
    client, wid, h = ws
    base = P + f"/workspaces/{wid}"
    def make(path, body, collection, n, **fields):
        r = client.post(base + path, headers=h, json=body)
        assert r.status_code in (200, 201), r.text
        clone(collection, r.json()["id"], n, **fields)

    make("/events", {"title": "Event 0", "slug": "event-0", "starts_at": "2027-01-01 18:00"}, "events", 55,
         title=lambda i: f"Event {i}", slug=lambda i: f"event-{i}")
    make("/announcements", {"title": "Note 0", "body": "Hello", "status": "draft"}, "announcements", 53,
         title=lambda i: f"Note {i}", is_pinned=lambda i: i == 40)
    make("/campaigns", {"name": "Fund 0", "slug": "fund-0", "target_amount": 1000}, "campaigns", 52,
         name=lambda i: f"Fund {i}", slug=lambda i: f"fund-{i}")
    make("/budgets", {"name": "Budget 0"}, "budgets", 51, name=lambda i: f"Budget {i}")
    make("/links", {"slug": "l0", "destination_url": "https://example.org"}, "short_links", 56,
         slug=lambda i: f"l{i}", click_count=lambda i: i, is_active=lambda i: i % 4 != 0)
    make("/reports/generate", {"title": "Report 0", "period_start": "2026-01-01", "period_end": "2026-06-30"}, "reports", 54,
         title=lambda i: f"Report {i}")

    pages_cover_everything(client, h, base + "/events", 55)
    pages_cover_everything(client, h, base + "/announcements", 53)
    pages_cover_everything(client, h, base + "/campaigns", 52)
    pages_cover_everything(client, h, base + "/budgets", 51)
    pages_cover_everything(client, h, base + "/links", 56)
    # The header totals cover every link, not just the first page.
    summary = client.get(base + "/links/summary", headers=h).json()
    assert summary == {"total": 56, "active": 43, "clicks": sum(range(56))}
    pages_cover_everything(client, h, base + "/reports", 54)
    # Pinned announcements still come first.
    assert client.get(base + "/announcements", headers=h).json()["items"][0]["title"] == "Note 40"
    # Archived announcements are listed on their own.
    store.update_many("announcements", {"title": {"$in": ["Note 1", "Note 2"]}}, {"status": "archived"})
    assert client.get(base + "/announcements", headers=h).json()["total"] == 51
    assert client.get(base + "/announcements?archived=true", headers=h).json()["total"] == 2


def test_campaign_contributions_and_totals(ws):
    client, wid, h = ws
    base = P + f"/workspaces/{wid}"
    campaign = client.post(base + "/campaigns", headers=h, json={"name": "Hall Fund", "slug": "hall", "target_amount": 100000}).json()
    stream = client.post(base + f"/campaigns/{campaign['id']}/streams", headers=h,
                         json={"name": "Alumni", "stream_type": "donation", "target_amount": 50000}).json()
    first = client.post(base + f"/campaigns/{campaign['id']}/contributions/manual", headers=h,
                        json={"stream_id": stream["id"], "contributor_name": "Giver 0", "amount": 100}).json()
    clone("contributions", first["id"], 60, stream_id=lambda i: stream["id"] if i < 30 else None,
          contributor_name=lambda i: f"Giver {i % 20}", contributor_email=lambda i: f"g{i % 20}@x.com" if i % 2 else None,
          status=lambda i: "confirmed" if i < 40 else "pending")
    first_doc = store.find_one("contributions", {"id": first["id"]})
    first_doc["status"] = "confirmed"
    store.save("contributions", first_doc)

    detail = client.get(base + f"/campaigns/{campaign['id']}", headers=h).json()
    assert len(detail["contributions"]) == 50 and detail["contribution_count"] == 60
    assert detail["funding_streams"][0]["raised_amount"] == 3000.0  # 30 confirmed on the stream
    # Contributors are grouped by email, else name: among the 40 confirmed, i%20 gives 20 people,
    # each seen once with an email (odd i) and once by name only (even i) -> 10 emails + 10 names.
    assert detail["contributor_count"] == 20
    pages_cover_everything(client, h, base + f"/campaigns/{campaign['id']}/contributions", 60)


def test_expenditures_invitations_and_my_tasks(ws):
    client, wid, h = ws
    base = P + f"/workspaces/{wid}"
    budget = client.post(base + "/budgets", headers=h, json={"name": "Week"}).json()
    line = client.post(base + f"/budgets/{budget['id']}/lines", headers=h, json={"name": "Venue", "planned_amount": 900000}).json()
    client.post(base + f"/budgets/{budget['id']}/lines/{line['id']}/expenditures", headers=h, json={"amount": 10, "notes": "Spend 0"})
    clone("expenditures", store.find_one("expenditures", {"budget_line_id": line["id"]}).id, 57, notes=lambda i: f"Spend {i}")
    pages_cover_everything(client, h, base + f"/budgets/{budget['id']}/lines/{line['id']}/expenditures", 57)

    role_id = client.get(base + "/roles", headers=h).json()[-1]["id"]
    invite = client.post(base + "/invitations", headers=h, json={"email": "i0@x.com", "role_id": role_id})
    assert invite.status_code == 201, invite.text
    clone("invitations", invite.json()["id"], 55, email=lambda i: f"i{i}@x.com", token=lambda i: f"tok-{i}",
          status=lambda i: "pending" if i < 52 else "accepted")
    pages_cover_everything(client, h, base + "/invitations?status=pending", 52)
    assert client.get(base + "/invitations", headers=h).json()["total"] == 55

    owner = store.find_one("workspace_members", {"workspace_id": wid})
    task = client.post(base + "/tasks", headers=h, json={"title": "Task 0", "assigned_to_member_id": owner.id}).json()
    clone("tasks", task["id"], 51, title=lambda i: f"Task {i}")
    pages_cover_everything(client, h, base + "/tasks/my", 51)
