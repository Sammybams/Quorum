"""Dues cycles and payments."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_dues(client, monkeypatch):
    import os, sys
    from app.database import store
    c = client; P="/api/v1"; ok=[]
    def check(n, cond, d=""): ok.append(bool(cond)); print(("PASS " if cond else "FAIL ")+n, "" if cond else d)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"o@x.com","password":pw("owner")})
    H={"Authorization":"Bearer "+r.json()["access_token"]}; w=c.get(P+"/workspaces/slug/acme").json()["id"]
    m = c.post(P+f"/workspaces/{w}/members", json={"full_name":"Ada Obi","email":"ada@x.com","role":"member"}, headers=H).json()
    check("zero-amount cycle rejected", c.post(P+f"/workspaces/{w}/dues-cycles", json={"name":"Bad","amount":0}, headers=H).status_code == 422)
    cy = c.post(P+f"/workspaces/{w}/dues-cycles", json={"name":"2026 Levy","amount":3500}, headers=H).json()
    r = c.post(P+f"/workspaces/{w}/dues-cycles/{cy['id']}/payments/manual", json={"member_id": m["id"], "method":"cash", "mark_paid": True}, headers=H)
    check("mark paid in one step uses cycle amount", r.status_code == 201 and r.json()["status"] == "paid" and r.json()["amount"] == 3500, r.text)
    listed = {x["id"]: x for x in c.get(P+f"/workspaces/{w}/members", headers=H).json()["items"]}
    check("member reads as paid for the current cycle", listed[m["id"]]["dues_status"] == "paid", listed.get(m["id"]))
    r = c.post(P+f"/workspaces/{w}/dues-cycles/{cy['id']}/payments/checkout", json={}, headers=H)
    check("payment link without member or email rejected", r.status_code == 422, r.text)
    r2 = c.post(P+"/auth/register", json={"organization_name":"Other Org","workspace_slug":"other","admin_name":"Other Owner","admin_email":"x@x.com","password":pw("owner")})
    H2={"Authorization":"Bearer "+r2.json()["access_token"]}; w2=c.get(P+"/workspaces/slug/other").json()["id"]
    cy2 = c.post(P+f"/workspaces/{w2}/dues-cycles", json={"name":"Other levy","amount":100}, headers=H2).json()
    r = c.post(P+f"/workspaces/{w2}/dues-cycles/{cy2['id']}/payments/manual", json={"member_id": m["id"], "mark_paid": True}, headers=H2)
    check("cannot record payment for another workspace's member", r.status_code == 404, r.text)

    assert all(ok), "see FAIL lines above"
