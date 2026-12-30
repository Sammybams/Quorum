"""Scheduling meetings: whose Google account is used, who is invited, and what happens when plans change."""

import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app import email as mail
from app.database import store
from app.routers import integrations
from app.services import google

from tests.helpers import pw

P = "/api/v1"
LATER = (datetime.utcnow() + timedelta(days=9)).strftime("%Y-%m-%d 15:00")


class FakeGoogle:
    """Google Calendar, as seen through our one request helper."""

    def __init__(self):
        self.events, self.calls = {}, []

    def __call__(self, url, *, method="GET", data=None, headers=None):
        path, query = url.split("?")[0], parse_qs(urlparse(url).query)
        body = json.loads(data) if data else {}
        self.calls.append((method, headers["Authorization"], body, query))
        if "/spaces/" in path:
            return {"name": "spaces/xyz"}
        if method == "POST":
            event = {"id": f"ev{len(self.events) + 1}", "htmlLink": "https://calendar.google.com/x"}
        else:
            event = self.events.get(path.split("/")[-1])
            if event is None:
                raise google.GoogleIntegrationError("Not found", 404)
            if method == "DELETE":
                del self.events[event["id"]]
                return {}
        event.update(body)
        if body.get("conferenceData"):
            event.update(hangoutLink="https://meet.google.com/abc-defg-hij", conferenceData={"conferenceId": "abc-defg-hij"})
        elif "conferenceData" in body:
            event.pop("hangoutLink", None)
        self.events[event["id"]] = event
        return event

    def invited(self, event_id="ev1"):
        return [person["email"] for person in self.events[event_id]["attendees"]]


@pytest.fixture
def calendar(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google, "_google_request", fake)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    return fake


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "hello@quorum.test")
    messages = []
    monkeypatch.setattr(mail, "_deliver", messages.append)
    return messages


@pytest.fixture
def council(client):
    r = client.post(P + "/auth/register", json={
        "organization_name": "Acme Union", "workspace_slug": "acme", "admin_name": "Olu Owner", "admin_email": "o@x.com", "password": pw("owner")})
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme").json()["id"]
    for name, address in (("Ada Obi", "ada@x.com"), ("Bola Ade", "bola@x.com")):
        client.post(P + f"/workspaces/{wid}/members", json={"full_name": name, "email": address, "role": "member"}, headers=headers)
    members = client.get(P + f"/workspaces/{wid}/members", headers=headers).json()["items"]
    store.update_one("users", {"email": "o@x.com"}, {"email_verified": True})
    return P + f"/workspaces/{wid}", headers, {m["email"]: m["id"] for m in members}, wid


def connect(wid, provider, address, scopes=google.GOOGLE_SCOPES):
    return store.insert("integrations", {
        "workspace_id": wid, "provider": provider, "status": "connected", "connected_email": address, "scope": " ".join(scopes),
        "access_token": f"token-{address}"})


def owner_id():
    return store.find_one("users", {"email": "o@x.com"}).id


def test_the_organisers_own_account_is_used_before_the_shared_one(client, council, calendar):
    base, headers, ids, wid = council
    connect(wid, "google_workspace", "union@x.com")
    connect(wid, f"google_user:{owner_id()}", "olu@gmail.com")
    connect(wid, "google_user:9999", "someone-else@gmail.com")
    body = {"title": "Exco", "scheduled_for": LATER, "schedule_on_google": True, "invitee_member_ids": [ids["ada@x.com"], 9999], "guest_emails": ["Dean@Uni.edu"]}
    meeting = client.post(base + "/meetings", json=body, headers=headers).json()
    assert meeting["scheduling_warning"] is None
    assert meeting["virtual_link"] == "https://meet.google.com/abc-defg-hij"
    assert calendar.calls[0][1] == "Bearer token-olu@gmail.com"
    assert calendar.invited() == ["ada@x.com", "dean@uni.edu"]

    client.post(base + "/meetings", json={**body, "google_account": "workspace"}, headers=headers)
    assert "Bearer token-union@x.com" in {call[1] for call in calendar.calls}


def test_a_link_from_somewhere_else_goes_on_the_calendar_event(client, council, calendar):
    base, headers, _ids, wid = council
    connect(wid, "google_workspace", "union@x.com")
    body = {"title": "Exco", "scheduled_for": LATER, "schedule_on_google": True, "virtual_link": "https://zoom.us/j/1", "create_meet_link": False}
    meeting = client.post(base + "/meetings", json=body, headers=headers).json()
    assert meeting["virtual_link"] == "https://zoom.us/j/1" and meeting["virtual_link_provider"] is None
    assert "conferenceData" not in calendar.events["ev1"]
    assert calendar.events["ev1"]["location"] == "https://zoom.us/j/1" and "https://zoom.us/j/1" in calendar.events["ev1"]["description"]


def test_changes_reach_google_without_losing_replies_or_people_added_there(client, council, calendar):
    base, headers, ids, wid = council
    connect(wid, "google_workspace", "union@x.com")
    body = {"title": "Exco", "scheduled_for": LATER, "schedule_on_google": True, "invitee_member_ids": [ids["ada@x.com"], ids["bola@x.com"]]}
    mid = client.post(base + "/meetings", json=body, headers=headers).json()["id"]
    calendar.events["ev1"]["attendees"][0]["responseStatus"] = "accepted"
    calendar.events["ev1"]["attendees"].append({"email": "added-in-google@x.com"})

    r = client.patch(base + f"/meetings/{mid}", json={"title": "Exco sync", "invitee_member_ids": [ids["ada@x.com"]], "create_meet_link": True}, headers=headers).json()
    event = calendar.events["ev1"]
    assert r["scheduling_warning"] is None and r["virtual_link"] == "https://meet.google.com/abc-defg-hij"
    assert event["summary"] == "Exco sync"
    assert event["attendees"] == [{"email": "ada@x.com", "responseStatus": "accepted"}, {"email": "added-in-google@x.com"}]

    # Saving with nothing changed must not email everyone again.
    calls = len(calendar.calls)
    client.patch(base + f"/meetings/{mid}", json={"title": "Exco sync", "create_meet_link": True}, headers=headers)
    assert len(calendar.calls) == calls

    r = client.patch(base + f"/meetings/{mid}", json={"virtual_link": "https://zoom.us/j/1"}, headers=headers).json()
    assert r["virtual_link"] == "https://zoom.us/j/1" and "hangoutLink" not in calendar.events["ev1"]

    r = client.post(base + f"/meetings/{mid}/cancel", headers=headers).json()
    assert r["status"] == "cancelled" and r["scheduling_warning"] is None and not calendar.events
    assert client.patch(base + f"/meetings/{mid}", json={"title": "Back on"}, headers=headers).status_code == 409


def test_a_disconnected_account_is_explained_not_hidden(client, council, calendar):
    base, headers, _ids, wid = council
    account = connect(wid, "google_workspace", "union@x.com")
    mid = client.post(base + "/meetings", json={"title": "Exco", "scheduled_for": LATER, "schedule_on_google": True}, headers=headers).json()["id"]
    store.delete_one("integrations", {"id": account.id})
    r = client.patch(base + f"/meetings/{mid}", json={"title": "Renamed"}, headers=headers).json()
    assert r["title"] == "Renamed" and "no longer connected" in r["scheduling_warning"]
    assert "Delete it there too" in client.post(base + f"/meetings/{mid}/cancel", headers=headers).json()["scheduling_warning"]


def test_without_google_quorum_emails_members_with_a_calendar_file(client, council, sent):
    base, headers, ids, _wid = council
    sent.clear()
    body = {"title": "Exco, week 2", "scheduled_for": LATER, "venue": "Board Room", "invitee_member_ids": [ids["ada@x.com"]]}
    mid = client.post(base + "/meetings", json=body, headers=headers).json()["id"]
    assert [m["To"] for m in sent] == ["ada@x.com"] and sent[0]["Subject"].startswith("Invitation: Exco, week 2")
    file = next(part for part in sent[0].walk() if part.get_content_type() == "text/calendar").get_content()
    assert f"DTSTART:{LATER[:10].replace('-', '')}T140000Z" in file.replace("\r", "") and "SUMMARY:Exco\\, week 2" in file

    sent.clear()
    client.patch(base + f"/meetings/{mid}", json={"venue": "Hall B", "invitee_member_ids": list(ids.values())}, headers=headers)
    assert {m["To"]: m["Subject"].split(":")[0] for m in sent} == {"ada@x.com": "Updated", "bola@x.com": "Invitation"}

    sent.clear()
    client.post(base + f"/meetings/{mid}/cancel", headers=headers)
    client.post(base + f"/meetings/{mid}/cancel", headers=headers)
    assert sorted(m["To"] for m in sent) == ["ada@x.com", "bola@x.com"]


def test_emails_need_a_proven_address_and_skip_meetings_already_held(client, council, sent):
    base, headers, ids, _wid = council
    mid = client.post(base + "/meetings", json={"title": "Old", "scheduled_for": "2026-01-05 10:00", "invitee_member_ids": [ids["ada@x.com"]]}, headers=headers).json()["id"]
    sent.clear()
    client.patch(base + f"/meetings/{mid}", json={"venue": "Hall B"}, headers=headers)
    assert not sent
    store.update_one("users", {"email": "o@x.com"}, {"email_verified": False})
    r = client.post(base + "/meetings", json={"title": "New", "scheduled_for": LATER, "invite_members": True}, headers=headers).json()
    assert "Verify your own email" in r["scheduling_warning"] and not sent


def test_connecting_your_own_google(client, council, calendar, monkeypatch):
    base, headers, _ids, wid = council
    url = client.post(base + "/integrations/google/mine/start", json={}, headers=headers).json()["authorization_url"]
    query = parse_qs(urlparse(url).query)
    assert "gmail.send" in query["scope"][0] and "calendar.events" in query["scope"][0]
    state = query["state"][0]
    back = client.get(P + "/integrations/google/callback", params={"code": "c", "state": state}, follow_redirects=False).headers["location"]
    assert "/acme/meetings/new?" in back

    granted = {"scope": "openid email"}
    monkeypatch.setattr(integrations, "exchange_google_code", lambda *, code: google.GoogleTokenBundle("tok", "ref", None, granted["scope"]))
    monkeypatch.setattr(integrations, "get_google_profile", lambda *, access_token: google.GoogleUserProfile("olu@gmail.com", "Olu"))
    finish = lambda path: client.post(base + path, json={"code": "c", "state": state}, headers=headers)
    assert "tick the boxes" in finish("/integrations/google/mine/complete").json()["detail"]
    granted["scope"] = google.GOOGLE_CALENDAR_EVENTS_SCOPE
    assert finish("/integrations/google/complete").status_code == 400, "can't be turned into the shared account"
    assert finish("/integrations/google/mine/complete").status_code == 200
    saved = store.find_one("integrations", {"workspace_id": wid})
    assert saved.provider == f"google_user:{owner_id()}" and saved.access_token is None
    status = client.get(base + "/integrations/status", headers=headers).json()
    assert status["my_google_email"] == "olu@gmail.com" and status["my_google_calendar"] and not status["google_connected"]
    client.delete(base + "/integrations/google/mine", headers=headers)
    assert not client.get(base + "/integrations/status", headers=headers).json()["my_google_calendar"]


def test_nobody_can_attach_a_google_account_to_the_shared_demo(client, calendar):
    headers = {"Authorization": "Bearer " + client.post(P + "/auth/demo-login").json()["access_token"]}
    wid = store.find_one("workspaces", {"slug": "engineering-faculty-council-demo"}).id
    assert client.post(P + f"/workspaces/{wid}/integrations/google/mine/start", json={}, headers=headers).status_code == 403


def test_removing_someone_forgets_their_google_account(client, council):
    base, headers, ids, wid = council
    ada = store.find_one("users", {"email": "ada@x.com"})
    connect(wid, f"google_user:{ada.id}", "ada@gmail.com")
    assert client.delete(base + f"/members/{ids['ada@x.com']}", headers=headers).status_code == 200
    assert not store.find_one("integrations", {"provider": f"google_user:{ada.id}"})


def test_lists_split_by_day_and_say_where_the_minutes_are(client, council):
    base, headers, _ids, _wid = council
    today = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")
    made = {}
    for title, when in (("Next", LATER), ("Today", f"{today}T00:05"), ("Before", "2026-02-01 10:00"), ("Long ago", "2026-01-01 10:00")):
        made[title] = client.post(base + "/meetings", json={"title": title, "scheduled_for": when}, headers=headers).json()["id"]
    titles = lambda when: [m["title"] for m in client.get(base + f"/meetings?when={when}", headers=headers).json()["items"]]
    assert titles("upcoming") == ["Today", "Next"] and titles("past") == ["Before", "Long ago"]
    state = lambda: next(m for m in client.get(base + "/meetings", headers=headers).json()["items"] if m["title"] == "Before")
    assert state()["minutes_state"] == "none"
    client.post(base + f"/meetings/{made['Before']}/transcript", json={"transcript": "We agreed a budget. It was long."}, headers=headers)
    assert state()["minutes_state"] == "none", "a transcript isn't minutes"
    client.patch(base + f"/meetings/{made['Before']}/minutes", json={"summary": "Agreed a budget."}, headers=headers)
    assert state()["minutes_state"] == "draft" and state()["transcript"] is None
    client.post(base + f"/meetings/{made['Before']}/minutes/publish", headers=headers)
    assert state()["minutes_state"] == "published"
    assert client.post(base + "/meetings", json={"title": "Bad", "scheduled_for": "soon"}, headers=headers).status_code == 422


def test_members_see_minutes_once_published(client, council):
    from app.security import create_access_token

    base, headers, _ids, _wid = council
    body = {"title": "Exec", "scheduled_for": LATER, "guest_emails": ["dean@uni.edu"]}
    mid = client.post(base + "/meetings", json=body, headers=headers).json()["id"]
    client.post(base + f"/meetings/{mid}/transcript", json={"transcript": "Private words. More of them."}, headers=headers)
    client.patch(base + f"/meetings/{mid}/minutes", json={"content": "## Decisions\n- One"}, headers=headers)
    ada = store.find_one("users", {"email": "ada@x.com"})
    member = {"Authorization": "Bearer " + create_access_token(str(ada.id))}
    seen = client.get(base + f"/meetings/{mid}", headers=member).json()
    assert seen["minutes_state"] == "draft" and seen["minutes"] is None and seen["transcript"] is None
    assert seen["guest_emails"] == [] and seen["guest_count"] == 1 and not seen["can_manage"]
    client.post(base + f"/meetings/{mid}/minutes/publish", headers=headers)
    assert client.get(base + f"/meetings/{mid}", headers=member).json()["minutes"]["content"]


def test_a_meeting_with_no_minutes_record_can_still_be_minuted(client, council):
    """The demo's sample meetings start without one; saving a transcript used to do nothing, silently."""
    base, headers, _ids, _wid = council
    mid = client.post(base + "/meetings", json={"title": "Exec", "scheduled_for": LATER}, headers=headers).json()["id"]
    url = base + f"/meetings/{mid}"
    forget = lambda: store.collection("meeting_minutes").delete_many({"meeting_id": mid})

    forget()
    assert client.post(url + "/minutes/publish", headers=headers).status_code == 400  # nothing written yet
    typed = client.patch(url + "/minutes", json={"summary": "By hand", "decisions": ["Agreed"]}, headers=headers)
    assert typed.status_code == 200
    assert client.get(url, headers=headers).json()["minutes_state"] == "draft"

    forget()
    drafted = client.post(url + "/transcript", json={"transcript": "We agreed a budget. It was long."}, headers=headers).json()
    assert drafted["minutes_state"] == "none" and drafted["transcript"]  # no AI here, so nothing pretends to be minutes
