"""Workspace-scoped public pages, short links and demo link repair."""

from datetime import datetime, timedelta
import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_public_urls(client, monkeypatch):
    import os, sys
    os.environ["APP_URL"] = "https://quorum-taupe.vercel.app"
    from app.database import store
    c = client; P = "/api/v1"; results = []
    def check(name, cond, detail=""):
        results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name, "" if cond else detail)

    def reg(slug, email):
        r = c.post(P+"/auth/register", json={"organization_name":f"Org {slug}","workspace_slug":slug,"admin_name":"Owner","admin_email":email,"password":pw("owner")})
        return r, {"Authorization": "Bearer " + r.json().get("access_token","")} if r.status_code == 201 else None
    for bad in ["login", "portal", "donate", "privacy", "Forgot Password"]:
        r = c.post(P+"/auth/register", json={"organization_name":"Some Org","workspace_slug":bad,"admin_name":"Owner","admin_email":f"{bad.replace(' ','')}@x.com","password":pw("owner")})
        check(f"reserved workspace slug '{bad}' rejected", r.status_code == 409, r.text)
    r, HA = reg("Acme Union", "a@x.com"); check("workspace slug normalised", r.json()["workspace_slug"] == "acme-union", r.text)
    r, HB = reg("beta-club", "b@x.com")
    wa = c.get(P+"/workspaces/slug/acme-union").json()["id"]; wb = c.get(P+"/workspaces/slug/beta-club").json()["id"]

    ev = {"title":"Sports Week","slug":"sports-week","event_type":"general","starts_at":"2026-12-20T10:00:00"}
    check("event created in A", c.post(P+f"/workspaces/{wa}/events", json=ev, headers=HA).status_code == 200)
    r = c.post(P+f"/workspaces/{wb}/events", json=ev, headers=HB)
    check("same event slug allowed in another workspace", r.status_code == 200, r.text)
    check("duplicate event slug in same workspace rejected", c.post(P+f"/workspaces/{wa}/events", json=ev, headers=HA).status_code == 409)
    camp = {"name":"Sports Fund","slug":"sports-fund","target_amount":100000}
    check("campaign in A", c.post(P+f"/workspaces/{wa}/campaigns", json=camp, headers=HA).status_code == 200)
    check("same campaign slug in B", c.post(P+f"/workspaces/{wb}/campaigns", json=camp, headers=HB).status_code == 200)
    check("duplicate campaign slug in A rejected", c.post(P+f"/workspaces/{wa}/campaigns", json=camp, headers=HA).status_code == 409)

    r = c.get(P+"/public/w/beta-club/e/sports-week"); check("scoped event resolves to B", r.status_code == 200 and r.json()["workspace_slug"] == "beta-club" and r.json()["path"] == "/beta-club/e/sports-week", r.text)
    r = c.get(P+"/public/w/acme-union/donate/sports-fund"); check("scoped campaign resolves to A", r.status_code == 200 and r.json()["workspace_slug"] == "acme-union" and r.json()["path"] == "/acme-union/donate/sports-fund", r.text)
    check("wrong workspace 404", c.get(P+"/public/w/acme-union/e/nope").status_code == 404 and c.get(P+"/public/w/nope/e/sports-week").status_code == 404)
    r = c.get(P+"/public/e/sports-week"); check("legacy event URL resolves to oldest (A) with path", r.status_code == 200 and r.json()["path"] == "/acme-union/e/sports-week", r.text)
    r = c.get(P+"/public/donate/sports-fund"); check("legacy campaign URL resolves with path", r.status_code == 200 and r.json()["path"] == "/acme-union/donate/sports-fund", r.text)

    ok = [c.post(P+"/public/w/acme-union/e/sports-week/rsvp", json={"full_name":f"Guest {i}","email":f"g{i}@x.com"}).status_code for i in range(3)]
    check("three different guests can RSVP (was failing after the first)", ok == [201, 201, 201], ok)
    check("same guest twice is idempotent", c.post(P+"/public/w/acme-union/e/sports-week/rsvp", json={"full_name":"Guest 0","email":"g0@x.com"}).status_code == 201 and store.count("event_attendees", {"email":"g0@x.com"}) == 1)
    r = c.post(P+"/public/w/acme-union/donate/sports-fund/submissions", json={"contributor_name":"Ada","amount":5000})
    check("scoped donation submission", r.status_code == 200, r.text)

    lk = {"slug":"Sports Week","destination_url":"https://example.com/form","title":"t"}
    r = c.post(P+f"/workspaces/{wa}/links", json=lk, headers=HA); check("short link created + normalised", r.status_code == 200 and r.json()["slug"] == "sports-week" and r.json()["short_url"] == "https://quorum-taupe.vercel.app/sports-week", r.text)
    r = c.post(P+f"/workspaces/{wb}/links", json=lk, headers=HB); check("taken short link -> clear 409", r.status_code == 409 and "already taken" in r.json()["detail"], r.text)
    for bad in ["privacy", "verify-email", "session", "login"]:
        r = c.post(P+f"/workspaces/{wa}/links", json={**lk, "slug": bad}, headers=HA); check(f"reserved short link '{bad}' rejected", r.status_code == 409, r.text)

    r = c.post(P+"/auth/demo-login"); check("demo login", r.status_code == 200)
    dl = {l.slug: l.destination_url for l in store.find_many("short_links", {"slug": {"$in": ["efc-levy","efc-sponsor"]}})}
    levy = store.find_one("dues_cycles", {"name": "2026 Leadership Levy"})
    levy_page = f"https://quorum-taupe.vercel.app/engineering-faculty-council-demo/pay/{levy.id}"
    check("demo links point at real pages", dl == {"efc-levy": levy_page, "efc-sponsor": "https://quorum-taupe.vercel.app/engineering-faculty-council-demo/donate/efc-engineering-week-fund"}, dl)
    ws = store.find_one("workspaces", {"slug": "engineering-faculty-council-demo"})
    store.update_one("short_links", {"slug": "efc-sponsor"}, {"destination_url": "https://quorum.ng/donate/x"})
    store.update_one("workspaces", {"id": ws.id}, {"demo_seed_version": 1})
    c.post(P+"/auth/demo-login")
    check("existing demo with old links is repaired", store.find_one("short_links", {"slug":"efc-sponsor"}).destination_url.startswith("https://quorum-taupe.vercel.app/"))

    store.update_one("short_links", {"slug": "efc-levy"}, {"destination_url": "https://quorum-taupe.vercel.app/portal/engineering-faculty-council-demo"})
    store.update_one("workspaces", {"id": ws.id}, {"demo_seed_version": 4})
    c.post(P+"/auth/demo-login")
    check("the live demo's levy link is moved to the payment page", store.find_one("short_links", {"slug":"efc-levy"}).destination_url == levy_page)

    assert all(results), "see FAIL lines above"


def test_portal_only_shows_announcements_meant_for_everyone(client):
    signup = {"organization_name": "Portal SA", "workspace_slug": "portal-sa", "admin_name": "Owner", "admin_email": "owner@portal.test", "password": pw("owner")}
    headers = {"Authorization": "Bearer " + client.post("/api/v1/auth/register", json=signup).json()["access_token"]}
    workspace_id = client.get("/api/v1/workspaces/slug/portal-sa", headers=headers).json()["id"]
    for title, audience in (("Welcome back", "all_members"), ("Pay your dues", "dues_defaulters"), ("Exco only", "admins")):
        created = client.post(
            f"/api/v1/workspaces/{workspace_id}/announcements",
            json={"title": title, "body": "Details inside.", "status": "published", "audience": audience},
            headers=headers,
        )
        assert created.status_code == 201, created.text
    portal = client.get("/api/v1/public/portal/portal-sa").json()
    assert [item["title"] for item in portal["announcements"]] == ["Welcome back"]


def test_portal_lists_only_upcoming_events_soonest_first(client):
    signup = {"organization_name": "Dates SA", "workspace_slug": "dates-sa", "admin_name": "Owner", "admin_email": "owner@dates.test", "password": pw("owner")}
    headers = {"Authorization": "Bearer " + client.post("/api/v1/auth/register", json=signup).json()["access_token"]}
    workspace_id = client.get("/api/v1/workspaces/slug/dates-sa", headers=headers).json()["id"]
    now = datetime.utcnow() + timedelta(hours=1)
    for slug, days in (("later", 9), ("past", -2), ("sooner", 3)):
        event = {"title": slug, "slug": slug, "event_type": "general", "starts_at": (now + timedelta(days=days)).strftime("%Y-%m-%d 16:00")}
        assert client.post(f"/api/v1/workspaces/{workspace_id}/events", json=event, headers=headers).status_code == 200
    portal = client.get("/api/v1/public/portal/dates-sa").json()
    assert [item["slug"] for item in portal["events"]] == ["sooner", "later"]


def test_the_demo_stays_current_without_duplicating_or_removing_anything(client):
    headers = {"Authorization": "Bearer " + client.post("/api/v1/auth/demo-login").json()["access_token"]}
    workspace = store.find_one("workspaces", {"slug": "engineering-faculty-council-demo"})
    names = ("users", "workspace_members", "members", "dues_cycles", "dues_payments", "events", "event_attendees", "announcements", "meetings",
             "tasks", "campaigns", "contributions", "short_links")
    before = {name: store.count(name) for name in names}
    today = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")

    overview = client.get(f"/api/v1/workspaces/slug/{workspace.slug}/overview", headers=headers).json()
    assert overview["upcoming_events"][0]["starts_at"].startswith(today), "something is always on today"
    assert overview["counts"]["members"] == 24 and overview["counts"]["paid_members"] == 17

    # A visitor adds something, then weeks go by.
    client.post(f"/api/v1/workspaces/{workspace.id}/announcements", json={"title": "Left by a visitor", "body": "Hello"}, headers=headers)
    store.update_many("events", {"workspace_id": workspace.id}, {"starts_at": "2026-01-01 10:00"})
    store.update_one("workspaces", {"id": workspace.id}, {"demo_current_on": "2026-01-01 v1"})
    client.post("/api/v1/auth/demo-login")

    after = {name: store.count(name) for name in names}
    assert after == {**before, "announcements": before["announcements"] + 1}
    assert store.count("events", {"workspace_id": workspace.id, "starts_at": {"$gte": today}}) == 5
    assert store.find_one("announcements", {"title": "Left by a visitor"}).status == "published"


def test_a_demo_that_cannot_be_refreshed_still_opens(client, monkeypatch):
    from app import demo_content

    monkeypatch.setattr(demo_content, "_move_dates", lambda *args: 1 / 0)
    assert client.post("/api/v1/auth/demo-login").status_code == 200
    assert "demo_current_on" not in store.find_one("workspaces", {"slug": "engineering-faculty-council-demo"})
