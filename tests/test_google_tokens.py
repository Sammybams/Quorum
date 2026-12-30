"""Google tokens are encrypted in the database, including ones saved before that was so."""

from datetime import datetime, timedelta

from app.database import store
from app.routers import integrations as routes
from app.security import create_access_token, create_signed_token
from app.services import google
from tests.helpers import pw

P = "/api/v1"


def _connect(client, monkeypatch, wid, access, refresh):
    tokens = google.GoogleTokenBundle(
        access_token=access, refresh_token=refresh, expires_at=datetime.utcnow() + timedelta(hours=1), scope="s"
    )
    monkeypatch.setattr(routes, "exchange_google_code", lambda code: tokens)
    monkeypatch.setattr(routes, "get_google_profile", lambda access_token: google.GoogleUserProfile(email="o@x.com", name="O"))
    if not store.find_by_id("workspaces", wid):
        r = client.post(f"{P}/auth/register", json={"organization_name": "Acme", "workspace_slug": "acme", "admin_name": "Owner",
                                                    "admin_email": "o@x.com", "password": pw("owner")})
        assert r.status_code == 201, r.text
    state = create_signed_token(str(wid), 900, {"type": "google_oauth", "workspace_id": wid, "workspace_slug": "acme", "user_id": 1})
    r = client.get(f"{P}/integrations/google/callback?code=c&state={state}", follow_redirects=False)
    assert r.status_code == 302 and "/acme/settings/integrations?google_code=c" in r.headers["location"], r.text
    headers = {"Authorization": "Bearer " + create_access_token("1")}
    r = client.post(f"{P}/workspaces/{wid}/integrations/google/complete", json={"code": "c", "state": state}, headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "connected", r.text
    return store.find_one("integrations", {"workspace_id": wid, "provider": "google_workspace"})


def test_connecting_stores_only_encrypted_tokens(client, monkeypatch):
    saved = _connect(client, monkeypatch, 1, "plain-access", "plain-refresh")
    assert "plain-access" not in str(saved) and "plain-refresh" not in str(saved)
    assert google.read_google_tokens(saved) == ("plain-access", "plain-refresh")
    assert google.access_token_for_integration(saved)[0] == "plain-access"


def test_reconnecting_keeps_the_refresh_token_google_did_not_resend(client, monkeypatch):
    _connect(client, monkeypatch, 1, "a1", "r1")
    assert google.read_google_tokens(_connect(client, monkeypatch, 1, "a2", None)) == ("a2", "r1")


def test_reconnecting_an_old_plain_record_keeps_its_refresh_token(client, monkeypatch):
    store.insert("integrations", {"workspace_id": 1, "provider": "google_workspace", "access_token": "a0", "refresh_token": "r0"})
    saved = _connect(client, monkeypatch, 1, "a1", None)
    assert google.read_google_tokens(saved) == ("a1", "r0") and saved["refresh_token"] is None


def test_existing_plain_tokens_are_encrypted_once(client):
    store.insert("integrations", {"workspace_id": 1, "provider": "google_workspace", "access_token": "old-a", "refresh_token": "old-r"})
    assert google.encrypt_stored_google_tokens(store) == 1
    saved = store.find_one("integrations", {"workspace_id": 1})
    assert "old-a" not in str(saved) and "old-r" not in str(saved)
    assert google.read_google_tokens(saved) == ("old-a", "old-r")
    assert google.encrypt_stored_google_tokens(store) == 0


def test_refreshed_token_is_encrypted(client, monkeypatch):
    saved = {"expires_at": datetime.utcnow() - timedelta(hours=1)}
    google.store_google_tokens(saved, "expired", "r1")
    fresh = google.GoogleTokenBundle(access_token="fresh-a", refresh_token=None, expires_at=None, scope="s")
    monkeypatch.setattr(google, "refresh_google_token", lambda refresh_token: fresh if refresh_token == "r1" else None)
    assert google.access_token_for_integration(saved)[0] == "fresh-a"
    assert google.read_google_tokens(saved) == ("fresh-a", "r1") and "fresh-a" not in str(saved)
