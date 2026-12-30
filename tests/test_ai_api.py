"""AI features through the API, with the Anthropic API faked."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_ai_api(client, monkeypatch):
    import os, sys, json
    import httpx2, anthropic
    from app.services.ai import anthropic_provider as ap
    script = []
    def handler(req):
        status, payload = script.pop(0)
        return httpx2.Response(status, json=payload)
    monkeypatch.setattr(ap, "_client", lambda key: anthropic.Anthropic(api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    from app.database import store
    c = client; P = "/api/v1"
    ok = []
    def check(n, cond, d=""): ok.append(cond); print(("PASS " if cond else "FAIL ") + n, "" if cond else d)
    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner One","admin_email":"owner@x.com","password":pw("owner")})
    H = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = c.get(P+"/workspaces/slug/acme", headers=H).json()["id"]
    st = c.get(P+f"/workspaces/{wid}/integrations/ai", headers=H).json()
    check("status: unavailable, no details", st["available"] is False and set(st) == {"available","usage","credits_per_job","needs_owner_verification","is_owner"} and set(st["usage"]) == {"used","limit","remaining","resets_on"}, st)
    m = c.post(P+f"/workspaces/{wid}/meetings", headers=H, json={"title":"Exco sync","meeting_type":"exco","scheduled_for":"2026-12-10 17:00","agenda":["Budget"]})
    check("meeting created", m.status_code in (200,201), m.text); mid = m.json()["id"]
    t = c.post(P+f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript":"We agreed to publish the budget. Owner will draft it by Friday."})
    check("transcript saved (no AI -> manual draft)", t.status_code in (200,201) and t.json()["minutes"]["ai_status"] == "manual_draft", t.text[:300])
    os.environ["ANTHROPIC_API_KEY"] = "k"
    data = {"summary":"Budget agreed","attendance_summary":"All","decisions":["Publish budget"],"minutes_markdown":"# Minutes","action_items":[{"description":"Draft budget","assigned_to_member_id":None,"due_date":"2026-12-12","priority":"high"}]}
    script[:] = [(200, {"id":"m","type":"message","role":"assistant","model":"claude-opus-5-5","stop_reason":"end_turn","stop_sequence":None,"content":[{"type":"text","text":json.dumps(data)}],"usage":{"input_tokens":10,"output_tokens":20}})]
    g = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H)
    j = g.json()
    check("minutes generated", g.status_code == 200 and j["minutes"]["ai_status"] == "generated" and j["minutes"]["generated_by_model"] == "claude-opus-5-5", g.text[:300])
    check("action item tagged ai", [a["generated_by"] for a in j["action_items"]] == ["ai"], j["action_items"])
    tasks = store.find_many("tasks", {"workspace_id": wid})
    check("task created and tagged ai", len(tasks) == 1 and tasks[0]["generated_by"] == "ai")
    usage = store.find_many("ai_usage", {"workspace_id": wid})
    check("usage logged with user", len(usage) == 1 and usage[0]["ok"] and usage[0]["user_id"] and usage[0]["output_tokens"] == 20, usage)
    # regenerate after failure: credits gone -> manual draft with message, old ai task removed? (kept until success)
    script[:] = [(400, {"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}})]
    g = c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H).json()
    check("failure -> plain message saved", g["minutes"]["ai_status"] == "generation_failed" and "available right now" in g["minutes"]["generation_error"] and "nthropic" not in g["minutes"]["generation_error"], g["minutes"])
    # legacy tag cleanup works
    store.update_one("tasks", {"id": tasks[0]["id"]}, {"generated_by": "anthropic"})
    script[:] = [(200, {"id":"m","type":"message","role":"assistant","model":"claude-opus-5-5","stop_reason":"end_turn","stop_sequence":None,"content":[{"type":"text","text":json.dumps(data)}],"usage":{"input_tokens":10,"output_tokens":20}})]
    c.post(P+f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H)
    check("old 'anthropic' tasks replaced on regenerate", [t["generated_by"] for t in store.find_many("tasks", {"workspace_id": wid})] == ["ai"])
    st = c.get(P+f"/workspaces/{wid}/integrations/ai", headers=H).json()
    check("status: available, no details", st["available"] is True and set(st) == {"available","usage","credits_per_job","needs_owner_verification","is_owner"} and "anthropic" not in json.dumps(st).lower(), st)

    assert all(ok), "see FAIL lines above"
