"""Sign-in, tenant isolation, invite links, Paystack webhook and password reset."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_auth_and_access(client, monkeypatch):
    import os, sys, hmac, hashlib, json
    from app.database import store

    c = client
    P = "/api/v1"
    results = []
    def check(name, cond, detail=""):
        results.append(cond); print(("PASS " if cond else "FAIL ") + name, "" if cond else detail)

    # indexes
    idx = store.collection("users").index_information()
    check("id index exists", any(v["key"][0][0] == "id" for v in idx.values()), idx)

    # register requires password
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"owner@x.com"})
    check("register without password rejected", r.status_code == 422, r.text)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"owner@x.com","password":pw("owner")})
    check("register ok", r.status_code == 201, r.text)
    owner = r.json(); H = {"Authorization": "Bearer " + owner["access_token"]}
    ws = c.get(P+"/workspaces/slug/acme").json(); wid = ws["id"]

    # login checks
    check("empty password login rejected", c.post(P+"/auth/login", json={"email":"owner@x.com","password":""}).status_code == 401)
    check("wrong password rejected", c.post(P+"/auth/login", json={"email":"owner@x.com","password":pw("wrong-guess")}).status_code == 401)
    check("right password ok", c.post(P+"/auth/login", json={"email":"owner@x.com","password":pw("owner")}).status_code == 200)

    # admin-created passwordless member cannot be claimed
    r = c.post(P+f"/workspaces/{wid}/members", json={"full_name":"Pat Member","email":"pat@x.com","role":"member"}, headers=H)
    check("create member", r.status_code == 200, r.text)
    r = c.post(P+"/auth/login", json={"email":"pat@x.com","password":pw("intruder")})
    check("passwordless account not claimable via login", r.status_code == 401, r.text)
    check("passwordless still has no hash", store.find_one("users", {"email":"pat@x.com"}).get("password_hash") is None)

    # unauthenticated reads blocked
    for path in [f"/workspaces/{wid}/members", f"/workspaces/{wid}/dues-payments", f"/workspaces/{wid}/dues-cycles",
                 f"/workspaces/{wid}/events", f"/workspaces/{wid}/campaigns", f"/workspaces/{wid}/links",
                 f"/workspaces/{wid}/announcements", f"/workspaces/{wid}/tasks", f"/workspaces/{wid}/budgets",
                 f"/workspaces/{wid}/meetings", f"/workspaces/{wid}/roles", "/workspaces/slug/acme/overview", "/workspaces"]:
        check(f"anon GET {path} -> 401", c.get(P+path).status_code == 401)
    for path in [f"/workspaces/{wid}/members", "/workspaces/slug/acme/overview", f"/workspaces/{wid}/budgets", "/workspaces"]:
        r = c.get(P+path, headers=H); check(f"owner GET {path} -> 200", r.status_code == 200, r.text[:200])

    # second workspace owner; attacker with invite link to acme tries to take over victim
    r = c.post(P+"/auth/register", json={"organization_name":"Beta Club","workspace_slug":"beta","admin_name":"Victim Owner","admin_email":"victim@x.com","password":pw("victim")})
    vH = {"Authorization": "Bearer " + r.json()["access_token"]}
    check("other tenant cannot read acme members", c.get(P+f"/workspaces/{wid}/members", headers=vH).status_code == 403)
    check("workspace list only shows own", [w["slug"] for w in c.get(P+"/workspaces", headers=vH).json()] == ["beta"])
    role_id = next(x["id"] for x in c.get(P+f"/workspaces/{wid}/roles", headers=H).json() if x["key"] == "core_member")
    token = c.post(P+f"/workspaces/{wid}/invite-links", json={"role_id": role_id}, headers=H).json()["token"]
    r = c.post(P+f"/join/{token}/accept", json={"full_name":"Evil","email":"victim@x.com","password":pw("attacker")})
    check("invite link cannot overwrite existing password", r.status_code == 401, r.text)
    check("victim password unchanged", c.post(P+"/auth/login", json={"email":"victim@x.com","password":pw("victim")}).status_code == 200)
    r = c.post(P+f"/join/{token}/accept", json={"full_name":"Victim Owner","email":"victim@x.com","password":pw("victim")})
    check("existing user joins with own password", r.status_code == 200, r.text)
    r = c.post(P+f"/join/{token}/accept", json={"full_name":"Evil","email":"pat@x.com","password":pw("attacker")})
    check("invite link cannot claim passwordless account", r.status_code == 409, r.text)
    r = c.post(P+f"/join/{token}/accept", json={"full_name":"New Person","email":"new@x.com","password":pw("newcomer")})
    check("new user joins via link", r.status_code == 200, r.text)
    # owner re-joining via core-member link keeps owner role
    r = c.post(P+f"/join/{token}/accept", json={"full_name":"Owner One","email":"owner@x.com","password":pw("owner")})
    check("owner not demoted by invite link", r.status_code == 200 and r.json()["role_key"] == "owner", r.text)


    # emailed invite lets a passwordless, single-workspace account set its first password
    inv = c.post(P+f"/workspaces/{wid}/invitations", json={"email":"pat@x.com","role_id": role_id}, headers=H).json()
    r = c.post(P+f"/invites/{inv['token']}/accept", json={"full_name":"Pat Member","password":pw("pat")})
    check("emailed invite claims passwordless single-workspace account", r.status_code == 200, r.text)
    check("pat can now log in", c.post(P+"/auth/login", json={"email":"pat@x.com","password":pw("pat")}).status_code == 200)
    # passwordless account that also belongs to another workspace cannot be claimed via invite
    store.insert("users", {"full_name":"Multi","email":"multi@x.com","password_hash":None,"email_verified":False})
    mu = store.find_one("users", {"email":"multi@x.com"})
    beta = c.get(P+"/workspaces/slug/beta").json()
    store.insert("workspace_members", {"workspace_id": beta["id"], "user_id": mu.id, "role_id": 1, "status":"active"})
    inv = c.post(P+f"/workspaces/{wid}/invitations", json={"email":"multi@x.com","role_id": role_id}, headers=H).json()
    r = c.post(P+f"/invites/{inv['token']}/accept", json={"full_name":"Evil","password":pw("attacker")})
    check("invite cannot claim passwordless account in another workspace", r.status_code == 409, r.text)

    # webhook
    r = c.post(P+"/webhooks/paystack", content=b'{"event":"charge.success","data":{"reference":"x"}}')
    check("unsigned webhook rejected", r.status_code == 401, r.text)
    store.insert("dues_payments", {"workspace_id": wid, "cycle_id": 1, "member_id": None, "amount": 5000, "method": "paystack", "gateway_ref": "REF1", "status": "initiated"})
    def signed(body):
        raw = json.dumps(body).encode()
        return c.post(P+"/webhooks/paystack", content=raw, headers={"x-paystack-signature": hmac.new(b"sk_test_x", raw, hashlib.sha512).hexdigest()})
    r = signed({"event":"charge.success","data":{"reference":"REF1","amount":100,"currency":"NGN"}})
    check("underpaid webhook not marked paid", r.json().get("status") == "amount_mismatch" and store.find_one("dues_payments", {"gateway_ref":"REF1"}).status == "initiated", r.text)
    r = signed({"event":"charge.success","data":{"reference":"REF1","amount":500000,"currency":"NGN"}})
    check("correct webhook marks paid", store.find_one("dues_payments", {"gateway_ref":"REF1"}).status == "paid", r.text)

    # reset revokes all sessions
    uid = store.find_one("users", {"email":"owner@x.com"}).id
    from app.routers.auth import _create_password_reset
    _create_password_reset(store, store.find_one("users", {"email":"owner@x.com"}))
    tok = store.find_many("password_reset_tokens", {"user_id": uid})[-1].token
    c.post(P+"/auth/reset-password", json={"token": tok, "password":pw("after-reset")})
    check("reset revokes all sessions", store.count("auth_sessions", {"user_id": uid, "revoked_at": None}) == 0)

    # demo login still works
    check("demo login works", c.post(P+"/auth/demo-login").status_code == 200)

    assert all(results), "see FAIL lines above"
