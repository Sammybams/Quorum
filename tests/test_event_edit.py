"""Editing events and who may do it."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_event_edit(client, monkeypatch):
    import os, sys
    c = client; P="/api/v1"; ok=[]
    def check(n, cond, d=""): ok.append(bool(cond)); print(("PASS " if cond else "FAIL ")+n, "" if cond else d)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"o@x.com","password":pw("owner")})
    H={"Authorization":"Bearer "+r.json()["access_token"]}; w=c.get(P+"/workspaces/slug/acme").json()["id"]
    ev = c.post(P+f"/workspaces/{w}/events", json={"title":"Dinner","slug":"dinner","starts_at":"2026-06-01 18:00","venue":"Hall"}, headers=H).json()
    check("no map link by default", ev["location_url"] is None and c.get(P+"/public/w/acme/e/dinner").json()["location_url"] is None)
    r = c.post(P+f"/workspaces/{w}/events", json={"title":"X","slug":"x","starts_at":"2026-06-01","location_url":"javascript:alert(1)"}, headers=H)
    check("javascript link rejected on create", r.status_code == 422, r.text)
    u = "https://maps.app.goo.gl/abc123"
    r = c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"location_url": u, "venue": "  Main Hall ", "title": "Dinner Night", "capacity": 50}, headers=H)
    check("edit details and add map link", r.status_code == 200 and r.json()["location_url"] == u and r.json()["venue"] == "Main Hall" and r.json()["title"] == "Dinner Night", r.text)
    check("public page gets map link", c.get(P+"/public/w/acme/e/dinner").json()["location_url"] == u)
    r = c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"location_url": ""}, headers=H)
    check("blank map link clears it", r.status_code == 200 and r.json()["location_url"] is None, r.text)
    check("empty title rejected", c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"title": "  "}, headers=H).status_code == 422)
    check("zero capacity rejected", c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"capacity": 0}, headers=H).status_code == 422)
    check("data: link rejected", c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"location_url": "data:text/html,hi"}, headers=H).status_code == 422)
    check("anonymous edit rejected", c.patch(P+f"/workspaces/{w}/events/{ev['id']}", json={"title": "Hack"}).status_code == 401)

    assert all(ok), "see FAIL lines above"
