"""The provider-agnostic AI layer: adapters, fallbacks and error mapping."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401


def test_ai_providers(client, monkeypatch):
    import json, os, sys
    import httpx2, anthropic, openai
    from app.services.ai import registry, tasks, anthropic_provider as ap, openai_provider as op
    from app.services import ai as ai_pkg

    calls = []   # (host, path, json body, headers)
    script = []  # queued (status, body) per request
    def handler(request):
        body = json.loads(request.content or b"{}")
        calls.append((request.url.host, request.url.path, body, dict(request.headers)))
        status, payload = script.pop(0)
        return httpx2.Response(status, json=payload)
    transport = httpx2.MockTransport(handler)
    def a_client(key): return anthropic.Anthropic(api_key=key, max_retries=0, http_client=httpx2.Client(transport=transport))
    def o_client(key, base): 
        kw = dict(api_key=key, max_retries=0, http_client=httpx2.Client(transport=transport))
        if base: kw["base_url"] = base
        return openai.OpenAI(**kw)
    monkeypatch.setattr(ap, "_client", a_client)
    monkeypatch.setattr(op, "_client", o_client)

    passed = failed = 0
    def check(name, cond, extra=""):
        nonlocal passed, failed
        print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra else "")); passed += bool(cond); failed += (not cond)

    minutes = {"summary": "S", "attendance_summary": "A", "decisions": ["D"], "minutes_markdown": "M",
               "action_items": [{"description": "Do it", "assigned_to_member_id": 1, "due_date": "2026-12-10", "priority": "high"},
                                {"description": "Ghost", "assigned_to_member_id": 99, "due_date": "soon", "priority": "urgent"}]}
    def a_ok(data, model="claude-opus-5-5", stop="end_turn"):
        return (200, {"id": "msg_1", "type": "message", "role": "assistant", "model": model, "stop_reason": stop, "stop_sequence": None,
                      "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": json.dumps(data) if not isinstance(data, str) else data}],
                      "usage": {"input_tokens": 120, "output_tokens": 340}})
    def o_ok(data, model="gpt-test", finish="stop"):
        return (200, {"id": "c1", "object": "chat.completion", "created": 1, "model": model,
                      "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": json.dumps(data), "refusal": None}}],
                      "usage": {"prompt_tokens": 50, "completion_tokens": 70, "total_tokens": 120}})
    def a_err(status, msg, typ="invalid_request_error"): return (status, {"type": "error", "error": {"type": typ, "message": msg}})
    def o_err(status, msg, code=None): return (status, {"error": {"message": msg, "type": "x", "code": code}})
    roster = [{"id": 1, "name": "Ayo"}]
    def gen(log=None): return tasks.generate_meeting_minutes(transcript="t", meeting_title="m", agenda=["a"], member_roster=roster, log_usage=log)

    # 1. Nothing configured
    check("not configured", not registry.ai_configured())
    try: gen(); check("raises when unconfigured", False)
    except tasks.AIError as e: check("raises when unconfigured", e.kind == "not_configured")

    # 2. Anthropic default
    os.environ["ANTHROPIC_API_KEY"] = "a-key"
    script[:] = [a_ok(minutes)]
    log = []
    d = gen(log.append)
    host, path, body, headers = calls[-1]
    check("anthropic host/path", host == "api.anthropic.com" and path.endswith("/messages"), path)
    check("default model opus 5.5", body["model"] == "claude-opus-5-5")
    check("json schema output sent", body.get("output_config", {}).get("format", {}).get("type") == "json_schema")
    check("effort sent", body["output_config"].get("effort") == "medium")
    check("server fallback on", body.get("fallbacks") == "default" and "server-side-fallback" in headers.get("anthropic-beta", ""))
    check("no temperature", "temperature" not in body)
    check("parsed + cleaned items", d.summary == "S" and len(d.action_items) == 2 and d.action_items[1].assigned_to_member_id is None and d.action_items[1].due_date is None and d.action_items[1].priority == "medium")
    check("provider/model recorded", d.provider == "anthropic" and d.model == "claude-opus-5-5")
    check("usage logged", log and log[0]["ok"] and log[0]["input_tokens"] == 120 and log[0]["task"] == "meeting_minutes")

    # 3. Legacy model env + older model shape
    os.environ["ANTHROPIC_MODEL"] = "claude-sonnet-4-20250514"
    script[:] = [a_ok(minutes, model="claude-sonnet-4-20250514")]
    gen(); body = calls[-1][2]
    check("legacy ANTHROPIC_MODEL respected", body["model"] == "claude-sonnet-4-20250514")
    check("older model: no output_config/fallbacks", "output_config" not in body and "fallbacks" not in body)
    del os.environ["ANTHROPIC_MODEL"]

    # 4. Credits exhausted with no backup
    script[:] = [a_err(400, "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.")]
    try: gen(); check("billing raises", False)
    except tasks.AIError as e: check("billing message plain", e.kind == "billing" and "out of credits" in str(e) and "{" not in str(e), str(e))

    # 5. Fallback to OpenAI when Anthropic has no credits
    os.environ["OPENAI_API_KEY"] = "o-key"; os.environ["AI_FALLBACKS"] = "openai:gpt-test"
    script[:] = [a_err(402, "Payment required"), o_ok(minutes)]
    log = []
    d = gen(log.append)
    host, path, body, headers = calls[-1]
    check("fell back to openai", d.provider == "openai" and d.model == "gpt-test" and host == "api.openai.com", host)
    check("openai json_schema strict", body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True)
    check("openai system+user messages", [m["role"] for m in body["messages"]] == ["user"] or [m["role"] for m in body["messages"]] == ["system", "user"])
    check("both attempts logged", [a["ok"] for a in log] == [False, True] and log[0]["error_kind"] == "billing")

    # 6. Both fail
    script[:] = [a_err(529, "Overloaded", "overloaded_error"), o_err(429, "You exceeded your current quota", "insufficient_quota")]
    try: gen(); check("all fail raises", False)
    except tasks.AIError as e: check("all fail: main error + backups note", e.kind == "unavailable" and "backup" in str(e), str(e))

    # 7. xAI as main provider
    del os.environ["AI_FALLBACKS"]
    os.environ["AI_PROVIDER"] = "grok"; os.environ["XAI_API_KEY"] = "x-key"; os.environ["AI_MODEL"] = "grok-test"
    script[:] = [o_ok(minutes, model="grok-test")]
    d = gen(); host = calls[-1][0]
    check("xai via alias, x.ai host", d.provider == "xai" and host == "api.x.ai", host)
    script[:] = [o_err(403, "Your team doesn't have any credits yet.")]
    try: gen()
    except tasks.AIError as e: check("xai credits -> billing", e.kind == "billing", str(e))

    # 8. Provider without model is skipped, misconfig described
    os.environ["AI_PROVIDER"] = "openai"; del os.environ["AI_MODEL"]
    desc = registry.describe()
    check("describe flags missing model", desc["tasks"]["meeting_minutes"][0]["problem"] == "No model set")
    check("describe has no secrets", "o-key" not in json.dumps(desc) and "a-key" not in json.dumps(desc))

    # 9. Per-task override
    os.environ["AI_PROVIDER"] = "anthropic"; os.environ["AI_REPORT_MODEL"] = "openai:gpt-report"
    routes = registry.routes_for("report_narrative")
    check("task override provider:model", routes[0] == registry.Route("openai", "gpt-report"))
    check("minutes unaffected by report override", registry.routes_for("meeting_minutes")[0].provider == "anthropic")

    # 10. Report narrative end to end through reports service (openai), truncation, refusal
    from app.services import reports as r
    snapshot = {"workspace": {"name": "W"}, "period": {"label": "P"}, "categories": [], "overall_score": 5.0, "overall_grade": "Fair"}
    script[:] = [o_ok({"executive_summary": ["E1"], "period_highlights": [], "categories": [], "recommendations": [], "handover_note": ["H"]}, model="gpt-report")]
    out = r.generate_report_narrative(snapshot, None)
    check("report via openai override", out["executive_summary"] == ["E1"] and out["handover_note"] == ["H"])
    script[:] = [o_ok({}, finish="length")]
    try: r.generate_report_narrative(snapshot, None)
    except r.ReportGenerationError as e: check("openai truncation message", "come through properly" in str(e))
    del os.environ["AI_REPORT_MODEL"]
    script[:] = [a_ok(minutes, stop="refusal")]
    try: gen()
    except tasks.AIError as e: check("anthropic refusal message", e.kind == "refusal")

    # 11. Bad JSON
    script[:] = [a_ok("Sure! here you go: not json")]
    try: gen()
    except tasks.AIError as e: check("bad json -> bad_response", e.kind == "bad_response")

    assert failed == 0, "see FAIL lines above"
