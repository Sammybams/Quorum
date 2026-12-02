"""List endpoints return one page at a time: {items, total, limit, offset}."""

from datetime import datetime, timedelta

import pytest

from app.database import store
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def workspace(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": pw("owner")})
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=headers).json()["id"]
    return wid, headers


def test_members_page_search_and_export(client, workspace):
    wid, h = workspace
    for i in range(54):
        r = client.post(P + f"/workspaces/{wid}/members", headers=h,
                        json={"full_name": f"Member {i:02d}", "email": f"m{i}@x.com", "role": "core_member", "level": "300"})
        assert r.status_code == 200, r.text
    first = client.get(P + f"/workspaces/{wid}/members", headers=h).json()
    assert first["total"] == 55 and first["limit"] == 50 and first["offset"] == 0 and len(first["items"]) == 50
    rest = client.get(P + f"/workspaces/{wid}/members?offset=50", headers=h).json()
    assert len(rest["items"]) == 5
    assert not {m["id"] for m in first["items"]} & {m["id"] for m in rest["items"]}

    found = client.get(P + f"/workspaces/{wid}/members?q=member 1", headers=h).json()
    assert found["total"] == 10 and all("Member 1" in m["full_name"] for m in found["items"])
    assert client.get(P + f"/workspaces/{wid}/members?q=M7@X.COM", headers=h).json()["total"] == 1
    # Regex characters are matched literally.
    assert client.get(P + f"/workspaces/{wid}/members?q=.*", headers=h).json()["total"] == 0

    assert client.get(P + f"/workspaces/{wid}/members?limit=0", headers=h).status_code == 422
    assert client.get(P + f"/workspaces/{wid}/members?limit=201", headers=h).status_code == 422
    assert client.get(P + f"/workspaces/{wid}/members?offset=-1", headers=h).status_code == 422

    csv = client.get(P + f"/workspaces/{wid}/members/export", headers=h)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("Name,") and len(lines) == 56


def test_meetings_and_tasks_pages(client, workspace):
    wid, h = workspace
    for i in range(7):
        r = client.post(P + f"/workspaces/{wid}/meetings", headers=h,
                        json={"title": f"Meeting {i}", "scheduled_for": f"2026-01-{i + 1:02d}T10:00:00"})
        assert r.status_code == 201, r.text
    page = client.get(P + f"/workspaces/{wid}/meetings?limit=3&offset=3", headers=h).json()
    assert page["total"] == 7 and len(page["items"]) == 3

    for i in range(6):
        r = client.post(P + f"/workspaces/{wid}/tasks", headers=h,
                        json={"title": f"Task {i}", "status": "done" if i % 2 else "todo"})
        assert r.status_code == 201, r.text
    tasks = client.get(P + f"/workspaces/{wid}/tasks?limit=4", headers=h).json()
    assert tasks["total"] == 6 and len(tasks["items"]) == 4
    done = client.get(P + f"/workspaces/{wid}/tasks?status=done", headers=h).json()
    assert done["total"] == 3 and all(t["status"] == "done" for t in done["items"])


def test_event_attendees_page(client, workspace):
    wid, h = workspace
    r = client.post(P + f"/workspaces/{wid}/events", headers=h, json={
        "title": "Freshers Night", "slug": "freshers-night", "starts_at": "2027-01-10T18:00:00"})
    assert r.status_code == 200, r.text
    event_id = r.json()["id"]
    now = datetime.utcnow()
    for i in range(60):
        store.insert("event_attendees", {
            "event_id": event_id, "workspace_id": wid, "member_id": None, "full_name": f"Guest {i:02d}",
            "email": f"g{i}@x.com", "status": "going", "rsvp_at": now - timedelta(minutes=i),
            "checked_in_at": now if i < 12 else None})

    detail = client.get(P + f"/workspaces/{wid}/events/{event_id}", headers=h).json()
    assert len(detail["attendees"]) == 50 and detail["attendee_count"] == 60 and detail["checked_in_count"] == 12

    base = P + f"/workspaces/{wid}/events/{event_id}/attendees"
    page = client.get(base + "?offset=50", headers=h).json()
    assert page["total"] == 60 and len(page["items"]) == 10
    assert client.get(base + "?checked_in=true", headers=h).json()["total"] == 12
    assert client.get(base + "?checked_in=false", headers=h).json()["total"] == 48
    assert client.get(base + "?q=guest 0", headers=h).json()["total"] == 10
    assert client.get(base + "?q=g5@x.com", headers=h).json()["total"] == 1


def test_pages_are_stable_when_sort_keys_tie(client, workspace):
    wid, h = workspace
    r = client.post(P + f"/workspaces/{wid}/events", headers=h, json={
        "title": "Rush Hour", "slug": "rush-hour", "starts_at": "2027-02-10T18:00:00"})
    event_id = r.json()["id"]
    same_moment = datetime(2027, 1, 1, 12, 0, 0)
    for i in range(45):
        store.insert("event_attendees", {
            "event_id": event_id, "workspace_id": wid, "member_id": None, "full_name": f"Tied {i:02d}",
            "email": f"t{i}@x.com", "status": "going", "rsvp_at": same_moment, "checked_in_at": None})
    base = P + f"/workspaces/{wid}/events/{event_id}/attendees?limit=10"
    seen = []
    for offset in range(0, 50, 10):
        seen += [a["id"] for a in client.get(base + f"&offset={offset}", headers=h).json()["items"]]
    assert len(seen) == 45 and len(set(seen)) == 45
