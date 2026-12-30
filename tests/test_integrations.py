"""Fireflies and Google integrations, with the external services stubbed."""

import base64, hashlib, hmac, json, os, sys  # noqa: F401

from app.database import store  # noqa: F401

from tests.helpers import pw


def test_integrations(client, monkeypatch):
    import os, sys
    from app import meeting_invites as invites
    from app.database import store
    from app.routers import integrations as integ, meetings as meet
    from app.services import fireflies as ff, google as g

    # --- stub external services ---
    ff_calls = {}
    def fake_verify(key):
        if key != "good-fireflies-key": raise ff.FirefliesError("Fireflies rejected the API key. Check it and try again.")
        return ff.FirefliesAccount(email="sec@school.edu", name="Sec")
    def fake_list(key, limit=15):
        ff_calls["list_key"] = key
        return [ff.FirefliesTranscriptSummary(id="t1", title="Exco sync", date=None, duration_minutes=42.0)]
    def fake_fetch(*, api_key, transcript_id):
        ff_calls["fetch_key"] = api_key
        return ff.FirefliesTranscript(transcript_id=transcript_id, title="Exco sync", transcript_text="Ada: We agreed to hold elections. Tunde will book the hall.", attended=[], emails={})
    monkeypatch.setattr(integ, "verify_fireflies_key", fake_verify)
    monkeypatch.setattr(integ, "list_fireflies_transcripts", fake_list)
    monkeypatch.setattr(meet, "fetch_fireflies_transcript", fake_fetch)
    cal = {}
    def fake_event(**kw):
        cal.update(kw); return g.GoogleCalendarEvent(event_id="ev1", html_link="https://calendar.google.com/ev1", meet_link="https://meet.google.com/abc-defg-hij", meeting_code="abc-defg-hij")
    monkeypatch.setattr(invites, "create_calendar_event", fake_event)
    monkeypatch.setattr(invites, "meet_space_name_for_code", lambda **kw: "spaces/xyz")
    monkeypatch.setattr(invites, "access_token_for_integration", lambda integration: ("tok", None))

    c = client; P = "/api/v1"; results = []
    def check(name, cond, detail=""):
        results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name, "" if cond else detail)

    r = c.post(P+"/auth/register", json={"organization_name":"Acme Union","workspace_slug":"acme","admin_name":"Owner","admin_email":"o@x.com","password":pw("owner")})
    H = {"Authorization": "Bearer " + r.json()["access_token"]}; wid = c.get(P+"/workspaces/slug/acme").json()["id"]

    r = c.get(P+f"/workspaces/{wid}/integrations", headers=H)
    ffo = [i for i in r.json() if i["provider"] == "fireflies"][0]
    check("fireflies starts not connected, no server key wording", ffo["status"] == "not_connected", ffo)
    check("bad key rejected", c.post(P+f"/workspaces/{wid}/integrations/fireflies", json={"api_key":"wrong-key-123"}, headers=H).status_code == 400)
    r = c.post(P+f"/workspaces/{wid}/integrations/fireflies", json={"api_key":"good-fireflies-key"}, headers=H)
    check("good key connects", r.status_code == 200 and r.json()["connected_email"] == "sec@school.edu", r.text)
    stored = store.find_one("integrations", {"workspace_id": wid, "provider": "fireflies"})
    check("key stored encrypted, not plaintext", "good-fireflies-key" not in str(stored) and stored.get("api_key_encrypted"))
    check("key never returned by API", "good-fireflies-key" not in c.get(P+f"/workspaces/{wid}/integrations", headers=H).text)
    r = c.get(P+f"/workspaces/{wid}/integrations/fireflies/transcripts", headers=H)
    check("lists transcripts with workspace key", r.status_code == 200 and r.json()[0]["id"] == "t1" and ff_calls["list_key"] == "good-fireflies-key", r.text)
    st = c.get(P+f"/workspaces/{wid}/integrations/status", headers=H).json()
    check("status endpoint", {k: st[k] for k in ("google_connected", "google_calendar", "google_email", "fireflies_connected", "my_google_calendar")} == {"google_connected": False, "google_calendar": False, "google_email": None, "fireflies_connected": True, "my_google_calendar": False}, st)

    # meeting without google -> warning, still created
    r = c.post(P+f"/workspaces/{wid}/meetings", json={"title":"Exco","scheduled_for":"2026-12-10 14:00","schedule_on_google":True}, headers=H)
    check("meeting saved with warning when Google not connected", r.status_code == 201 and "Connect" in (r.json()["scheduling_warning"] or ""), r.text)
    mid = r.json()["id"]
    r = c.post(P+f"/workspaces/{wid}/meetings/{mid}/sync-transcript/fireflies", json={"transcript_id":"t1"}, headers=H)
    check("fireflies import uses workspace key", r.status_code == 200 and ff_calls["fetch_key"] == "good-fireflies-key" and "elections" in r.json()["transcript"], r.text[:200])

    # connect google with calendar scope
    store.insert("integrations", {"workspace_id": wid, "provider": "google_workspace", "status": "connected", "connected_email": "o@x.com", "scope": " ".join(g.GOOGLE_SCOPES), "access_token": "x"})
    inv_role = [x for x in c.get(P+f"/workspaces/{wid}/roles", headers=H).json() if x["key"]=="core_member"][0]["id"]
    c.post(P+f"/workspaces/{wid}/members", json={"full_name":"Ada Obi","email":"ada@x.com","role":"member"}, headers=H)
    r = c.post(P+f"/workspaces/{wid}/meetings", json={"title":"Planning","scheduled_for":"2026-12-11 15:30","agenda":["Budget"],"schedule_on_google":True,"invite_members":True,"add_fireflies_notetaker":True,"duration_minutes":90,"time_zone":"Africa/Lagos"}, headers=H)
    m = r.json()
    check("google meeting gets Meet link + calendar link", m["virtual_link"] == "https://meet.google.com/abc-defg-hij" and m["calendar_event_link"] and not m["scheduling_warning"], m)
    check("invites members (not organizer) + fireflies notetaker", cal["attendee_emails"] == ["ada@x.com", "fred@fireflies.ai"], cal.get("attendee_emails"))
    check("time and duration passed", cal["start"].isoformat() == "2026-12-11T15:30:00" and cal["duration_minutes"] == 90 and cal["time_zone"] == "Africa/Lagos")
    check("space name stored for transcript sync", store.find_one("meetings", {"id": m["id"]}).get("google_space_name") == "spaces/xyz")
    check("disconnect fireflies", c.delete(P+f"/workspaces/{wid}/integrations/fireflies", headers=H).status_code == 200 and not c.get(P+f"/workspaces/{wid}/integrations/status", headers=H).json()["fireflies_connected"])

    assert all(results), "see FAIL lines above"
