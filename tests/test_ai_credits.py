"""Credits cost the same whichever AI does the job, our own cost is recorded, and free AI needs a
verified owner."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from app.database import store
from app.services import ai
from app.services.ai import pricing, registry
from app.services.ai.openai_provider import _output_tokens

from tests.helpers import pw

P = "/api/v1"


def _workspace(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme", "admin_name": "Owner One", "admin_email": "o@x.com", "password": pw("owner")})
    return {"Authorization": "Bearer " + r.json()["access_token"]}, store.find_one("workspaces", {"slug": "acme"})


@pytest.mark.parametrize("model", ["claude-opus-5-5", "gpt-6.2-sol", "gemini-4-hydrogen", "someone-elses-model"])
def test_same_credits_for_every_model(model):
    log = ai.usage_logger(store, 1)
    log({"task": "meeting_minutes", "model": model, "ok": True, "input_tokens": 15_000, "output_tokens": 6_000})
    log({"task": "meeting_minutes", "model": model, "ok": False})
    assert ai.ai_usage_summary(store, 1)["used"] == 10


def test_cost_is_recorded_and_differs_by_model(monkeypatch):
    assert pricing.cost_usd("claude-opus-5-5", 15_000, 6_000) == 0.18
    assert pricing.cost_usd("gpt-6.2-sol-2026-11-01", 15_000, 6_000) == 0.09
    assert pricing.cost_usd("models/gemini-4-hydrogen", 1_000_000, 0) == 1.5
    assert pricing.cost_usd("new-model", 1_000_000, 1_000_000) is None
    monkeypatch.setenv("AI_MODEL_PRICES", '{"new-model": [0.5, 2]}')
    assert pricing.cost_usd("new-model", 1_000_000, 1_000_000) == 2.5
    monkeypatch.setenv("AI_MODEL_PRICES", "junk")
    assert pricing.cost_usd("claude-opus-5-5", 15_000, 6_000) == 0.18


def test_cost_report_gives_the_break_even_credit_price():
    rows = [{"ok": True, "task": "meeting_minutes", "model": "claude-opus-5-5", "input_tokens": 15_000, "output_tokens": 6_000}]
    line = pricing.cost_report(rows, 1400)[0]
    assert "₦252 each" in line and "₦25.2 per credit" in line


def test_a_job_needs_enough_credits_left(monkeypatch):
    workspace = store.insert("workspaces", {"slug": "a", "name": "A", "ai_monthly_credits": 15})
    assert ai.ai_quota_message(store, workspace.id, "meeting_minutes") is None
    ai.usage_logger(store, workspace.id)({"task": "report_narrative", "model": "m", "ok": True})
    assert "5 of its 15 AI credits left" in ai.ai_quota_message(store, workspace.id, "meeting_minutes")


def test_allowances_and_use_from_before_credits_convert():
    workspace = store.insert("workspaces", {"slug": "a", "name": "A", "ai_monthly_quota": 7})
    store.insert("ai_usage", {"workspace_id": workspace.id, "ok": True, "created_at": datetime.utcnow()})
    usage = ai.ai_usage_summary(store, workspace.id)
    assert (usage["used"], usage["limit"]) == (10, 70)


def test_gemini_works_like_the_other_providers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("AI_MODEL", "gemini-4-hydrogen")
    assert registry.primary_provider() == "gemini" and registry.ai_configured("meeting_minutes")
    monkeypatch.setenv("AI_FALLBACKS", "google:gemini-helium")
    assert registry.routes_for("meeting_minutes")[1] == registry.Route("gemini", "gemini-helium")


def test_hidden_thinking_tokens_count_towards_cost():
    assert _output_tokens(SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=400)) == 300
    assert _output_tokens(SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150)) == 50
    assert _output_tokens(None) is None


def test_unverified_owner_is_blocked_until_they_verify(client, monkeypatch):
    from app.email import EmailResult
    from app.routers import auth

    sent = []
    monkeypatch.setattr(auth, "send_verification_email", lambda **kw: sent.append(kw["token"]) or EmailResult(status="sent"))
    H, workspace = _workspace(client)
    # No email service: nobody could verify, so nobody is blocked.
    assert ai.ai_block_message(store, workspace.id, 1, "meeting_minutes") is None
    assert client.post(P + "/auth/resend-verification", headers=H).status_code == 503

    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "q@test")
    assert "confirm their email" in ai.ai_block_message(store, workspace.id, 1, "meeting_minutes")
    status = client.get(P + f"/workspaces/{workspace.id}/integrations/ai", headers=H).json()
    assert status["needs_owner_verification"] and status["is_owner"]

    assert client.post(P + "/auth/resend-verification").status_code == 401
    assert client.post(P + "/auth/resend-verification", headers=H).status_code == 200
    assert client.post(P + "/auth/verify-email", json={"token": sent[-1]}).status_code == 200
    assert ai.ai_block_message(store, workspace.id, 1, "meeting_minutes") is None
    assert "already confirmed" in client.post(P + "/auth/resend-verification", headers=H).json()["message"]


def test_resend_is_limited(client, monkeypatch):
    from app.email import EmailResult
    from app.routers import auth

    monkeypatch.setattr(auth, "send_verification_email", lambda **kw: EmailResult(status="sent"))
    H, _ = _workspace(client)
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "q@test")
    codes = [client.post(P + "/auth/resend-verification", headers=H).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


@pytest.mark.parametrize("kind", ["not_configured", "billing", "auth", "forbidden", "model", "rejected", "unavailable", "too_large", "refusal"])
def test_people_never_see_who_runs_the_ai(kind):
    message = ai.AIError("OpenAI is out of credits. Check OPENAI_API_KEY.", kind, "openai").public_message
    assert message and "openai" not in message.lower() and "_" not in message
