"""Rate limits on sign-in, emails, public forms, link clicks and AI."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_rate_limits(client, monkeypatch):
    import os, sys, json
    from app import rate_limit
    from app.database import store
    c = client; P = "/api/v1"
    ok = []
    def check(n, cond, d=""): ok.append(cond); print(("PASS " if cond else "FAIL ") + n, "" if cond else d)
    def ip(addr): return {"CF-Connecting-IP": addr}

    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"owner@x.com","password":pw("owner")})
    H = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = c.get(P+"/workspaces/slug/acme", headers=H).json()["id"]
    rate_limit.reset()

    # login: per account
    codes = [c.post(P+"/auth/login", json={"email":"owner@x.com","password":pw("wrong-guess")}, headers=ip("1.1.1.1")).status_code for _ in range(9)]
    check("8 wrong passwords allowed, 9th blocked", codes[:8] == [401]*8 and codes[8] == 429, codes)
    r = c.post(P+"/auth/login", json={"email":"owner@x.com","password":pw("owner")}, headers=ip("2.2.2.2"))
    check("the real owner elsewhere isn't locked out by a stranger's guesses", r.status_code == 200, r.text)
    r = c.post(P+"/auth/login", json={"email":"owner@x.com","password":pw("owner")}, headers=ip("1.1.1.1"))
    check("lock message", r.status_code == 429 and "Retry-After" in r.headers and "15 minutes" in r.json()["detail"], r.text)
    r = c.post(P+"/auth/login", json={"email":"other@x.com","password":pw("bad")}, headers=ip("1.1.1.1"))
    check("other account from same IP unaffected", r.status_code == 401, r.text)

    # login: per IP spraying
    rate_limit.reset()
    codes = [c.post(P+"/auth/login", json={"email":f"u{i}@x.com","password":pw("bad")}, headers=ip("3.3.3.3")).status_code for i in range(61)]
    check("61st login from one IP blocked", codes[-1] == 429 and codes[-2] == 401, codes[-3:])
    check("different IP still fine", c.post(P+"/auth/login", json={"email":"z@x.com","password":pw("bad")}, headers=ip("4.4.4.4")).status_code == 401)

    # forgot password: per email
    rate_limit.reset()
    codes = [c.post(P+"/auth/forgot-password", json={"email":"owner@x.com"}, headers=ip(f"5.5.5.{i}")).status_code for i in range(4)]
    check("3 reset emails per account per hour", codes == [200,200,200,429], codes)
    check("reset tokens created only 3 times", len(store.find_many("password_reset_tokens", {})) == 3)

    # X-Forwarded-For: last entry wins (forged first entry ignored)
    rate_limit.reset()
    for i in range(10):
        c.post(P+"/auth/forgot-password", json={"email":f"n{i}@x.com"}, headers={"X-Forwarded-For": f"9.9.9.{i}, 7.7.7.7"})
    r = c.post(P+"/auth/forgot-password", json={"email":"n99@x.com"}, headers={"X-Forwarded-For": "8.8.8.8, 7.7.7.7"})
    check("forged XFF prefix doesn't bypass IP limit", r.status_code == 429, r.status_code)

    # public RSVP
    rate_limit.reset()
    c.post(P+f"/workspaces/{wid}/events", headers=H, json={"title":"Gala","slug":"gala","starts_at":"2027-01-10 18:00"})
    codes = [c.post(P+"/public/w/acme/e/gala/rsvp", json={"full_name":f"P {i}","email":f"p{i}@x.com"}, headers=ip("6.6.6.6")).status_code for i in range(101)]
    check("100 RSVPs per network per hour, then 429", codes[:100].count(201) == 100 and codes[100] == 429, (codes.count(201), codes[-1]))

    # link clicks dedupe
    rate_limit.reset()
    link = c.post(P+f"/workspaces/{wid}/links", headers=H, json={"slug":"form","destination_url":"https://example.com"})
    link_id = link.json()["id"]
    for _ in range(5): c.post(P+"/public/click", json={"link_id": link_id}, headers=ip("1.2.3.4"))
    c.post(P+"/public/click", json={"link_id": link_id}, headers=ip("5.6.7.8"))
    r = c.get(P+"/public/r/form", headers=ip("1.2.3.4"))
    count = store.find_by_id("short_links", link_id)["click_count"]
    check("clicks counted once per visitor (2 visitors -> 2)", count == 2, count)
    check("redirect still works when not counted", r.status_code == 200 and r.json()["destination_url"].startswith("https://example.com"), r.text)

    # AI per-user brake
    monkeypatch.setenv("AI_MONTHLY_CREDITS", "1000")
    rate_limit.reset()
    os.environ["ANTHROPIC_API_KEY"] = "k"
    import httpx2, anthropic
    from app.services.ai import anthropic_provider as ap
    calls = []
    data = {"summary":"S","attendance_summary":"A","decisions":[],"minutes_markdown":"M","action_items":[]}
    def handler(req):
        calls.append(1)
        return httpx2.Response(200, json={"id":"m","type":"message","role":"assistant","model":"claude-opus-5-5","stop_reason":"end_turn","stop_sequence":None,"content":[{"type":"text","text":json.dumps(data)}],"usage":{"input_tokens":1,"output_tokens":1}})
    monkeypatch.setattr(ap, "_client", lambda key: anthropic.Anthropic(api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    mid = c.post(P+f"/workspaces/{wid}/meetings", headers=H, json={"title":"Sync","meeting_type":"exco","scheduled_for":"2026-12-10 17:00","agenda":[]}).json()["id"]
    c.post(P+f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript":"We agreed things today at length."})
    statuses = [c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()["minutes"]["ai_status"] for _ in range(21)]
    check("20 AI calls/hour per user (incl. transcript save), then manual draft", len(calls) == 20 and statuses[-1] == "generation_failed", (len(calls), statuses[-3:]))
    last = c.get(P+f"/workspaces/{wid}/meetings/{mid}", headers=H).json()["minutes"]["generation_error"]
    check("brake message is plain", last and "used a lot" in last, last)
    rep = c.post(P+f"/workspaces/{wid}/reports/generate", headers=H, json={"title":"Semester audit","period_start":"2026-01-01","period_end":"2026-06-30"}).json()
    check("report falls back to template when braked", rep["status"] == "complete" and "used a lot" in (rep["generation_error"] or "") and len(calls) == 20, rep.get("generation_error"))

    assert all(ok), "see FAIL lines above"
