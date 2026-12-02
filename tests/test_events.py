"""Events, RSVPs, covers and attendee repair."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_events(client, monkeypatch):
    import os, sys, base64
    from app.database import store
    c = client; P="/api/v1"; ok=[]
    def check(n, cond, d=""): ok.append(bool(cond)); print(("PASS " if cond else "FAIL ")+n, "" if cond else d)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"o@x.com","password":pw("owner")})
    H={"Authorization":"Bearer "+r.json()["access_token"]}; w=c.get(P+"/workspaces/slug/acme").json()["id"]
    ev = c.post(P+f"/workspaces/{w}/events", json={"title":"Dinner","slug":"dinner","starts_at":"2026-06-01 18:00"}, headers=H).json()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00"*200
    du = "data:image/png;base64," + base64.b64encode(png).decode()
    r = c.put(P+f"/workspaces/{w}/events/{ev['id']}/cover", json={"data_url": du}, headers=H)
    check("upload cover", r.status_code == 200 and r.json()["thumbnail_url"].startswith(f"/public/events/{ev['id']}/cover?v="), r.text)
    r = c.get(P+f"/public/events/{ev['id']}/cover")
    check("public cover served", r.status_code == 200 and r.content == png and r.headers["content-type"] == "image/png" and "immutable" in r.headers["cache-control"], r.headers)
    r = c.put(P+f"/workspaces/{w}/events/{ev['id']}/cover", json={"data_url": "data:image/png;base64," + base64.b64encode(b"<svg>"*20).decode()}, headers=H)
    check("non-image bytes rejected", r.status_code == 422, r.text)
    r = c.put(P+f"/workspaces/{w}/events/{ev['id']}/cover", json={"data_url": "data:image/svg+xml;base64," + base64.b64encode(b"<svg>"*20).decode()}, headers=H)
    check("svg type rejected", r.status_code == 422, r.text)
    big = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"\x00"*(2*1024*1024+10)).decode()
    r = c.put(P+f"/workspaces/{w}/events/{ev['id']}/cover", json={"data_url": big}, headers=H)
    check("oversize rejected", r.status_code in (413, 422), r.status_code)
    r = c.put(P+f"/workspaces/{w}/events/{ev['id']}/cover", json={"data_url": du})
    check("anonymous upload rejected", r.status_code == 401, r.status_code)
    pub = c.get(P+"/public/w/acme/e/dinner").json()
    check("public event exposes cover path", pub["thumbnail_url"].startswith("/public/events/"), pub)
    det = c.get(P+f"/workspaces/{w}/events/{ev['id']}", headers=H).json()
    check("detail says owner can view attendees", det["can_view_attendees"] is True, det)
    r = c.delete(P+f"/workspaces/{w}/events/{ev['id']}/cover", headers=H)
    check("remove cover", r.status_code == 200 and r.json()["thumbnail_url"] is None and c.get(P+f"/public/events/{ev['id']}/cover").status_code == 404, r.text)
    # demo repair
    from app.demo_seed import ensure_demo_workspace
    ws, _ = ensure_demo_workspace(store)
    evs = store.find_many("events", {"workspace_id": ws.id})
    check("demo counts match attendees", all(e.rsvp_count == store.count("event_attendees", {"event_id": e.id}) for e in evs) and len(evs) == 2, [(e.slug, e.rsvp_count, store.count("event_attendees", {"event_id": e.id})) for e in evs])
    review = store.find_one("events", {"slug": "efc-treasury-welfare-review"})
    store.delete_many("event_attendees", {"event_id": review.id}); store.update_one("events", {"id": review.id}, {"rsvp_count": 5})
    store.update_one("workspaces", {"id": ws.id}, {"demo_seed_version": 3})
    ensure_demo_workspace(store)
    check("old demo repaired on reseed", store.count("event_attendees", {"event_id": review.id}) == 5 and store.find_one("events", {"id": review.id}).rsvp_count == 5)
    ensure_demo_workspace(store)
    check("repair is idempotent", store.count("event_attendees", {"event_id": review.id}) == 5)

    assert all(ok), "see FAIL lines above"
