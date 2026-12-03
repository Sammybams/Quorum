"""Budgets, lines and spend, per workspace."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_budgets(client, monkeypatch):
    import os, sys
    from app.database import store
    c = client; P="/api/v1"; ok=[]
    def check(n, cond, d=""): ok.append(bool(cond)); print(("PASS " if cond else "FAIL ")+n, "" if cond else d)
    j = c.post(P+"/auth/demo-login").json(); H={"Authorization":"Bearer "+j["access_token"]}
    wid = c.get(P+"/workspaces/slug/engineering-faculty-council-demo").json()["id"]
    b = c.get(P+f"/workspaces/{wid}/budgets", headers=H).json()["items"][0]
    line = [l for l in c.get(P+f"/workspaces/{wid}/budgets/{b['id']}", headers=H).json()["lines"] if l["name"]=="Volunteer logistics"][0]
    r = c.post(P+f"/workspaces/{wid}/budgets/{b['id']}/lines/{line['id']}/expenditures", json={"amount":50000}, headers=H)
    check("log spend on seeded demo line", r.status_code == 201 and r.json()["actual_amount"] == line["actual_amount"] + 50000, r.text)
    # simulate an old seeded line without workspace_id, then the seed repair
    store.collection("budget_lines").update_many({"budget_id": b["id"]}, {"$unset": {"workspace_id": ""}})
    r = c.post(P+f"/workspaces/{wid}/budgets/{b['id']}/lines/{line['id']}/expenditures", json={"amount":1000}, headers=H)
    check("old line without workspace_id still works and is backfilled", r.status_code == 201 and store.find_one("budget_lines", {"id": line["id"]}).get("workspace_id") == wid, r.text)
    store.update_one("workspaces", {"id": wid}, {"demo_seed_version": 2}); c.post(P+"/auth/demo-login")
    check("seed repair backfills all demo lines", store.count("budget_lines", {"budget_id": b["id"], "workspace_id": {"$exists": False}}) == 0)
    r2 = c.post(P+"/auth/register", json={"organization_name":"Other Org","workspace_slug":"other-org","admin_name":"Other Owner","admin_email":"o2@x.com","password":pw("owner")})
    H2={"Authorization":"Bearer "+r2.json()["access_token"]}; w2=c.get(P+"/workspaces/slug/other-org").json()["id"]
    check("other workspace cannot log spend on this budget", c.post(P+f"/workspaces/{w2}/budgets/{b['id']}/lines/{line['id']}/expenditures", json={"amount":1}, headers=H2).status_code == 404)

    assert all(ok), "see FAIL lines above"
