"""Editing budgets and lines, spend history and corrections."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_budget_edit(client, monkeypatch):
    import os, sys
    from app.database import store
    c = client; P="/api/v1"; ok=[]
    def check(n, cond, d=""): ok.append(bool(cond)); print(("PASS " if cond else "FAIL ")+n, "" if cond else d)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"o@x.com","password":pw("owner")})
    H={"Authorization":"Bearer "+r.json()["access_token"]}; w=c.get(P+"/workspaces/slug/acme").json()["id"]; B=P+f"/workspaces/{w}/budgets"
    b = c.post(B, json={"name":"Sports Week","period_label":"Q1"}, headers=H).json()
    r = c.patch(f"{B}/{b['id']}", json={"name":"Sports Week 2027","status":"active","period_label":"Q2"}, headers=H)
    check("rename budget + status", r.status_code == 200 and r.json()["name"] == "Sports Week 2027" and r.json()["status"] == "active", r.text)
    check("invalid status rejected", c.patch(f"{B}/{b['id']}", json={"status":"bogus"}, headers=H).status_code == 422)
    line = c.post(f"{B}/{b['id']}/lines", json={"name":"Venue","planned_amount":100000}, headers=H).json()
    r = c.patch(f"{B}/{b['id']}/lines/{line['id']}", json={"name":"Venue hire","planned_amount":120000,"notes":"Main hall"}, headers=H)
    check("edit line", r.status_code == 200 and r.json()["name"] == "Venue hire" and r.json()["planned_amount"] == 120000 and r.json()["notes"] == "Main hall", r.text)
    c.post(f"{B}/{b['id']}/lines/{line['id']}/expenditures", json={"amount":50000,"notes":"Deposit"}, headers=H)
    c.post(f"{B}/{b['id']}/lines/{line['id']}/expenditures", json={"amount":5000,"notes":"typo"}, headers=H)
    items = c.get(f"{B}/{b['id']}/lines/{line['id']}/expenditures", headers=H).json()["items"]
    check("spend history lists entries", len(items) == 2, items)
    typo = [i for i in items if i["notes"] == "typo"][0]
    r = c.patch(f"{B}/{b['id']}/lines/{line['id']}/expenditures/{typo['id']}", json={"amount":15000}, headers=H)
    check("correct an entry adjusts actual", r.status_code == 200 and r.json()["actual_amount"] == 65000, r.text)
    dep = [i for i in items if i["notes"] == "Deposit"][0]
    r = c.delete(f"{B}/{b['id']}/lines/{dep['id'] and line['id']}/expenditures/{dep['id']}", headers=H)
    check("delete entry adjusts actual", r.status_code == 200 and r.json()["actual_amount"] == 15000, r.text)
    check("budget totals follow", c.get(f"{B}/{b['id']}", headers=H).json()["actual_total"] == 15000)
    r2 = c.post(P+"/auth/register", json={"organization_name":"Other Org","workspace_slug":"other","admin_name":"Other Owner","admin_email":"x@x.com","password":pw("owner")})
    H2={"Authorization":"Bearer "+r2.json()["access_token"]}; w2=c.get(P+"/workspaces/slug/other").json()["id"]
    check("other workspace cannot edit line", c.patch(P+f"/workspaces/{w2}/budgets/{b['id']}/lines/{line['id']}", json={"name":"hack"}, headers=H2).status_code == 404)
    check("other workspace cannot delete budget", c.delete(P+f"/workspaces/{w2}/budgets/{b['id']}", headers=H2).status_code == 404)
    line2 = c.post(f"{B}/{b['id']}/lines", json={"name":"Food","planned_amount":30000}, headers=H).json()
    check("delete line", c.delete(f"{B}/{b['id']}/lines/{line2['id']}", headers=H).status_code == 204 and len(c.get(f"{B}/{b['id']}", headers=H).json()["lines"]) == 1)
    check("delete budget removes lines and spend", c.delete(f"{B}/{b['id']}", headers=H).status_code == 204 and store.count("budget_lines", {"budget_id": b["id"]}) == 0 and store.count("expenditures", {"budget_line_id": line["id"]}) == 0)

    assert all(ok), "see FAIL lines above"
