"""AI drafting runs in the background: requests return at once, pages poll for the result."""

import json
import threading
import time
from datetime import datetime, timedelta

import anthropic
import httpx2
import pytest

from app import jobs
from app.database import store
from app.services.ai import anthropic_provider as ap

P = "/api/v1"

MINUTES = {"summary": "S", "attendance_summary": "A", "decisions": ["D"], "minutes_markdown": "M", "action_items": [
    {"description": "Book the hall", "assigned_to_member_id": None, "due_date": None, "priority": "high"}]}
NARRATIVE = {"executive_summary": ["AI summary"], "period_highlights": ["H"], "categories": [], "recommendations": [], "handover_note": ["N"]}


class FakeAI:
    """Anthropic stand-in. Each call waits for `release` so tests can see the 'generating' state."""

    def __init__(self):
        self.release = threading.Event()
        self.calls = []

    def handler(self, request):
        body = json.loads(request.content)
        prompt = body["messages"][0]["content"]
        self.calls.append(prompt)
        assert self.release.wait(10), "test never released the AI call"
        if "audit report" in prompt or "Snapshot JSON" in prompt:
            data = NARRATIVE
        else:
            data = dict(MINUTES, summary="second" if "SECOND TRANSCRIPT" in prompt else "first")
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
            "stop_sequence": None, "content": [{"type": "text", "text": json.dumps(data)}], "usage": {"input_tokens": 1, "output_tokens": 1}})


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    fake = FakeAI()
    monkeypatch.setattr(ap, "_client", lambda key: anthropic.Anthropic(
        api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(fake.handler))))
    jobs.INLINE = False
    yield fake
    fake.release.set()
    assert jobs.drain(timeout=10), "background jobs should finish before the next test"


@pytest.fixture
def workspace(client):
    r = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme",
                    "admin_name": "Owner One", "admin_email": "owner@x.com", "password": "owner-pass-1"})
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}
    wid = client.get(P + "/workspaces/slug/acme", headers=headers).json()["id"]
    return wid, headers


def wait_for(fetch, done, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fetch()
        if done(value):
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out; last value {value!r}")


def new_meeting(client, wid, headers):
    return client.post(P + f"/workspaces/{wid}/meetings", headers=headers, json={
        "title": "Sync", "meeting_type": "exco", "scheduled_for": "2026-12-10 17:00", "agenda": []}).json()["id"]


def test_minutes_draft_in_background(client, ai, workspace):
    wid, H = workspace
    mid = new_meeting(client, wid, H)
    started = time.time()
    r = client.post(P + f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript": "We agreed things at length."})
    assert time.time() - started < 2, "the request should not wait for the AI"
    assert r.json()["minutes"]["ai_status"] == "generating"
    get = lambda: client.get(P + f"/workspaces/{wid}/meetings/{mid}", headers=H).json()
    assert get()["minutes"]["ai_status"] == "generating"

    # Regenerate while drafting: no second AI call.
    r = client.post(P + f"/workspaces/{wid}/meetings/{mid}/generate-minutes", headers=H)
    assert r.json()["minutes"]["ai_status"] == "generating"
    wait_for(lambda: len(ai.calls), lambda n: n >= 1)
    time.sleep(0.2)
    assert len(ai.calls) == 1

    ai.release.set()
    done = wait_for(get, lambda d: d["minutes"]["ai_status"] != "generating")
    assert done["minutes"]["ai_status"] == "generated"
    assert done["minutes"]["summary"] == "first"
    assert [a["description"] for a in done["action_items"]] == ["Book the hall"]


def test_new_transcript_supersedes_running_draft(client, ai, workspace):
    wid, H = workspace
    mid = new_meeting(client, wid, H)
    client.post(P + f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript": "FIRST TRANSCRIPT text here."})
    wait_for(lambda: len(ai.calls), lambda n: n >= 1)
    client.post(P + f"/workspaces/{wid}/meetings/{mid}/transcript", headers=H, json={"transcript": "SECOND TRANSCRIPT text here."})
    wait_for(lambda: len(ai.calls), lambda n: n >= 2)
    ai.release.set()
    get = lambda: client.get(P + f"/workspaces/{wid}/meetings/{mid}", headers=H).json()
    done = wait_for(get, lambda d: d["minutes"]["ai_status"] != "generating")
    time.sleep(0.3)  # let the older job finish too; it must not overwrite
    assert get()["minutes"]["summary"] == "second"


def test_interrupted_draft_can_be_retried(client, workspace):
    wid, H = workspace
    mid = new_meeting(client, wid, H)
    minutes = store.find_one("meeting_minutes", {"meeting_id": mid})
    minutes.update(ai_status="generating", generation_job="gone", generation_started_at=datetime.utcnow() - timedelta(minutes=30))
    store.save("meeting_minutes", minutes)
    m = client.get(P + f"/workspaces/{wid}/meetings/{mid}", headers=H).json()["minutes"]
    assert m["ai_status"] == "generation_failed"
    assert "interrupted" in m["generation_error"]


def test_report_numbers_now_summary_later(client, ai, workspace):
    wid, H = workspace
    r = client.post(P + f"/workspaces/{wid}/reports/generate", headers=H,
                    json={"title": "Semester audit", "period_start": "2026-01-01", "period_end": "2026-06-30"}).json()
    assert r["status"] == "generating"
    assert r["overall_score"] is not None and r["data_snapshot"], "scores are ready straight away"
    ai.release.set()
    get = lambda: client.get(P + f"/workspaces/{wid}/reports/{r['id']}", headers=H).json()
    done = wait_for(get, lambda d: d["status"] != "generating")
    assert done["status"] == "complete"
    assert done["ai_narrative"]["executive_summary"] == ["AI summary"]
    assert done["generation_error"] is None


def test_interrupted_report_gets_standard_summary(client, ai, workspace):
    wid, H = workspace
    r = client.post(P + f"/workspaces/{wid}/reports/generate", headers=H,
                    json={"title": "Semester audit", "period_start": "2026-01-01", "period_end": "2026-06-30"}).json()
    report = store.find_by_id("reports", r["id"])
    report["generation_started_at"] = datetime.utcnow() - timedelta(minutes=30)
    store.save("reports", report)
    listed = client.get(P + f"/workspaces/{wid}/reports", headers=H).json()["items"]
    assert listed[0]["status"] == "complete"
    detail = client.get(P + f"/workspaces/{wid}/reports/{r['id']}", headers=H).json()
    assert "interrupted" in detail["generation_error"]
    assert detail["ai_narrative"]["executive_summary"], "falls back to the standard template"
