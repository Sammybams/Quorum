"""Monthly AI quota and the transcript length cap."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_ai_quota(client, monkeypatch):
    import os, sys, json
    from app import rate_limit
    from app.database import store
    c = client; P = "/api/v1"
    ok = []
    def check(n, cond, d=""): ok.append(cond); print(("PASS " if cond else "FAIL ") + n, "" if cond else d)
    def ip(addr): return {"CF-Connecting-IP": addr}

    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"owner@x.com","password":pw("owner")})
    from datetime import datetime, timedelta
    from app.services import ai as aimod
    os.environ["AI_MONTHLY_CREDITS"] = "30"
    os.environ["ANTHROPIC_API_KEY"] = "k"
    import httpx2, anthropic
    from app.services.ai import anthropic_provider as ap
    calls = []
    data = {"summary":"S","attendance_summary":"A","decisions":["D"],"minutes_markdown":"M","action_items":[]}
    fail = {"on": False}
    def handler(req):
        calls.append(1)
        if fail["on"]:
            return httpx2.Response(529, json={"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}})
        return httpx2.Response(200, json={"id":"m","type":"message","role":"assistant","model":"claude-opus-5-5","stop_reason":"end_turn","stop_sequence":None,"content":[{"type":"text","text":json.dumps(data)}],"usage":{"input_tokens":1,"output_tokens":1}})
    monkeypatch.setattr(ap, "_client", lambda key: anthropic.Anthropic(api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    H = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = c.get(P+"/workspaces/slug/acme", headers=H).json()["id"]
    rate_limit.reset()

    st = c.get(P+f"/workspaces/{wid}/integrations/ai", headers=H).json()
    check("status shows usage 0 of 30", st["available"] and st["usage"]["used"] == 0 and st["usage"]["limit"] == 30, st)
    check("status has no provider details", set(st) == {"available","usage","credits_per_job","needs_owner_verification","is_owner"} and "anthropic" not in json.dumps(st).lower(), st)

    mid = c.post(P+f"/workspaces/{wid}/meetings", headers=H, json={"title":"Sync","meeting_type":"exco","scheduled_for":"2026-12-10 17:00","agenda":[]}).json()["id"]
    # too-long manual transcript rejected
    r = c.post(P+f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript":"a" * (aimod.MAX_TRANSCRIPT_CHARS + 1)})
    check("over-long transcript rejected with plain message", r.status_code == 400 and "200,000" in r.json()["detail"] and not calls, r.text[:200])

    c.post(P+f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript":"We agreed things today at length."})
    check("first draft uses AI", len(calls) == 1)
    # failed tries don't use credits
    fail["on"] = True
    m = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()["minutes"]
    fail["on"] = False
    st = c.get(P+f"/workspaces/{wid}/integrations/ai", headers=H).json()["usage"]
    check("failed AI try is free", st["used"] == 10 and m["ai_status"] == "generation_failed", (st, m["ai_status"]))
    c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H)
    c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H)
    n = len(calls)
    m = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()["minutes"]
    check("4th draft over quota: no AI call, manual draft", len(calls) == n and m["ai_status"] == "generation_failed", (len(calls)-n, m["ai_status"]))
    check("quota message plain with reset date", "0 of its 30 AI credits left" in (m["generation_error"] or "") and "reset on" in m["generation_error"], m["generation_error"])
    st = c.get(P+f"/workspaces/{wid}/integrations/ai", headers=H).json()["usage"]
    check("usage shows 30 of 30, 0 remaining", st["used"] == 30 and st["remaining"] == 0, st)

    rep = c.post(P+f"/workspaces/{wid}/reports/generate", headers=H, json={"title":"Semester audit","period_start":"2026-01-01","period_end":"2026-06-30"}).json()
    check("report over quota uses template", rep["status"] == "complete" and "0 of its 30" in (rep["generation_error"] or "") and len(calls) == n, rep.get("generation_error"))

    # workspace override
    ws = store.find_by_id("workspaces", wid); ws["ai_monthly_credits"] = 40; store.save("workspaces", ws)
    m = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()["minutes"]
    check("workspace override raises the cap", m["ai_status"] == "generated" and len(calls) == n + 1, m["ai_status"])
    ws["ai_monthly_credits"] = None; store.save("workspaces", ws)

    # last month's use doesn't count
    for doc in store.find_many("ai_usage", {"workspace_id": wid}):
        doc["created_at"] = datetime.utcnow().replace(day=1) - timedelta(days=2); store.save("ai_usage", doc)
    check("last month's drafts don't count", aimod.ai_usage_summary(store, wid)["used"] == 0)
    check("December resets on 1 January", aimod._month_bounds(datetime(2026,12,15))[1] == datetime(2027,1,1))
    check("resets_on is first of next month", aimod.ai_usage_summary(store, wid)["resets_on"].endswith("-01"))

    # imported over-long transcript: kept, but no AI
    meeting = store.find_by_id("meetings", mid); meeting["transcript"] = "b" * (aimod.MAX_TRANSCRIPT_CHARS + 5); store.save("meetings", meeting)
    n = len(calls)
    m = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()["minutes"]
    check("imported long transcript: no AI call, plain message", len(calls) == n and "too long for AI drafting" in (m["generation_error"] or ""), m["generation_error"])

    os.environ["AI_MONTHLY_CREDITS"] = "junk"
    check("bad env falls back to default 20", aimod.monthly_credits(None) == 20)

    assert all(ok), "see FAIL lines above"
