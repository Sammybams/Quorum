"""Web addresses that change, confirming an email, the Verified badge, and starting a second association."""

import pytest

from app.addresses import MOST_OLD_ADDRESSES
from app.database import store
from tests.helpers import Phone, pw
from tests.test_security import P, join, register, role_of, wid_of


@pytest.fixture
def acme(client):
    _, headers = register(client)
    return wid_of("acme"), headers


@pytest.fixture
def emails(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "hello@quorum.example")
    sent = []
    monkeypatch.setattr("app.email._deliver", sent.append)
    return sent


def move(client, wid, headers, slug):
    return client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"slug": slug})


# --- Old addresses ---------------------------------------------------------------------------


def test_old_links_keep_leading_to_the_association(client, acme):
    wid, headers = acme
    client.post(f"{P}/workspaces/{wid}/events", headers=headers, json={"title": "Gala", "slug": "gala", "starts_at": "2030-01-05 10:00"})
    client.post(f"{P}/workspaces/{wid}/campaigns", headers=headers, json={"name": "Bus", "slug": "bus", "target_amount": 1000})
    dues = client.post(f"{P}/workspaces/{wid}/dues-cycles", headers=headers, json={"name": "Levy", "amount": 500}).json()["id"]
    assert move(client, wid, headers, "acme-new").status_code == 200
    for address in ("acme", "acme-new"):
        assert client.get(f"{P}/public/portal/{address}").json()["workspace"]["slug"] == "acme-new"
        for page in ("e/gala", "donate/bus", f"dues/{dues}"):
            found = client.get(f"{P}/public/w/{address}/{page}")
            assert found.status_code == 200 and found.json()["workspace_slug"] == "acme-new", page
        assert client.get(f"{P}/workspaces/slug/{address}").json()["slug"] == "acme-new"
        assert client.get(f"{P}/workspaces/slug/{address}/overview", headers=headers).status_code == 200
    assert client.post(f"{P}/public/w/acme/e/gala/rsvp", json={"full_name": "Guest One", "email": "g@x.com"}).status_code == 201
    signed_in = client.post(f"{P}/auth/login", json={"email": "owner@x.com", "password": pw("acme"), "workspace_slug": "acme"})
    assert signed_in.json()["workspace_slug"] == "acme-new"


def test_nobody_else_can_take_an_old_address(client, acme):
    wid, headers = acme
    move(client, wid, headers, "acme-new")
    _, stranger = register(client, "beta", "beta@x.com")
    taken = client.post(f"{P}/auth/register", json={"organization_name": "Fake", "workspace_slug": "acme", "admin_name": "Mallory",
                        "admin_email": "m@x.com", "password": pw("m")})
    assert taken.status_code == 409 and "already taken" in taken.json()["detail"]
    assert store.find_one("users", {"email": "m@x.com"}) is None, "no half-made account"
    assert move(client, wid_of("beta"), stranger, "acme").status_code == 409
    assert client.post(f"{P}/workspaces", headers=stranger, json={"name": "Fake", "slug": "ACME"}).status_code == 409
    check = client.get(f"{P}/public/address", params={"value": "acme"}).json()
    assert (check["free"], check["suggestion"]) == (False, "acme-2")


def test_an_association_can_go_back_to_its_old_address(client, acme):
    wid, headers = acme
    move(client, wid, headers, "acme-new")
    assert client.get(f"{P}/public/address", params={"value": "acme", "workspace_id": wid}).json()["free"] is True
    assert move(client, wid, headers, "acme").json()["slug"] == "acme"
    saved = store.find_by_id("workspaces", wid)
    assert saved.former_slugs == ["acme-new"]


def test_addresses_cannot_be_hoarded(client, acme):
    wid, headers = acme
    codes = [move(client, wid, headers, f"acme-{i}").status_code for i in range(MOST_OLD_ADDRESSES + 1)]
    assert codes == [200] * MOST_OLD_ADDRESSES + [409]
    assert move(client, wid, headers, "acme-0").status_code == 200, "one it already holds"


@pytest.mark.parametrize("value, free, address", [
    ("Chess Club", True, "chess-club"), ("login", False, "login"), ("!", False, "!"), ("acme", False, "acme"),
])
def test_checking_an_address(client, acme, value, free, address):
    check = client.get(f"{P}/public/address", params={"value": value}).json()
    assert (check["free"], check["address"]) == (free, address)
    assert free or check["problem"]


# --- Confirming the owner's email ------------------------------------------------------------


def test_inviting_and_collecting_money_wait_for_the_owners_email(client, acme, emails):
    wid, headers = acme
    core = role_of("acme", "core_member").id
    base = f"{P}/workspaces/{wid}"
    attempts = [
        ("invitations", {"email": "pal@x.com", "role_id": core}), ("invite-links", {"role_id": core}),
        ("members", {"full_name": "Pal Two", "email": "pal2@x.com"}), ("dues-cycles", {"name": "Levy", "amount": 500}),
        ("campaigns", {"name": "Bus", "slug": "bus", "target_amount": 10}),
        ("verification", {"school": "Unilag", "proof": "Our page names me as president."}),
    ]
    for path, body in attempts:
        refused = client.post(f"{base}/{path}", headers=headers, json=body)
        assert refused.status_code == 403 and "Confirm your email first" in refused.json()["detail"], path
    bank = client.put(f"{base}/payout-account", headers=headers, json={"bank_id": 1, "account_number": "0123456789", "password": pw("acme")})
    assert bank.status_code == 403 and "Confirm your email" in bank.json()["detail"]
    treasurer, _ = join(client, "acme", "tre@x.com", role_of("acme", "president").id if role_of("acme", "president") else role_of("acme", "owner").id)
    refused = client.post(f"{base}/dues-cycles", headers=treasurer, json={"name": "Levy", "amount": 500})
    assert refused.status_code == 403 and "owner@x.com" not in refused.text
    assert client.post(f"{base}/tasks", headers=headers, json={"title": "Look around"}).status_code == 201, "everything else works"
    assert client.get(f"{P}/auth/two-step", headers=headers).json()["confirm_email"] == "owner@x.com"

    store.update_one("users", {"email": "owner@x.com"}, {"email_verified": True})
    assert client.get(f"{P}/auth/two-step", headers=headers).json()["confirm_email"] is None
    for path, body in attempts:
        assert client.post(f"{base}/{path}", headers=headers, json=body).status_code in (200, 201), path


def test_resetting_a_password_by_email_confirms_it(client, acme, emails):
    client.post(f"{P}/auth/forgot-password", json={"email": "owner@x.com"})
    token = store.find_one("password_reset_tokens", {}).token
    assert client.post(f"{P}/auth/reset-password", json={"token": token, "password": pw("new")}).status_code == 200
    assert store.find_one("users", {"email": "owner@x.com"}).email_verified is True


# --- A second association --------------------------------------------------------------------


def test_someone_with_an_account_can_start_another_association(client, acme):
    _, headers = acme
    again = client.post(f"{P}/auth/register", json={"organization_name": "Chess", "workspace_slug": "chess", "admin_name": "Owner One",
                        "admin_email": "owner@x.com", "password": pw("x")})
    assert again.status_code == 409 and "Sign in" in again.json()["detail"]
    made = client.post(f"{P}/workspaces", headers=headers, json={"name": "Chess Club", "slug": "chess", "university": "University of Lagos",
                       "body_type": "club_association", "admin_role": "secretary"})
    assert made.status_code == 200 and made.json()["description"] == "University of Lagos · Club or Association"
    mine = {w["workspace_slug"]: w["role_key"] for w in client.get(f"{P}/auth/me", headers=headers).json()["workspaces"]}
    assert mine == {"acme": "owner", "chess": "owner"}
    assert client.get(f"{P}/workspaces/{made.json()['id']}/members", headers=headers).json()["items"][0]["level"] == "Secretary"


def test_an_unconfirmed_email_or_the_demo_cannot_start_another(client, acme, emails):
    _, headers = acme
    assert client.post(f"{P}/workspaces", headers=headers, json={"name": "More", "slug": "more"}).status_code == 403
    demo = {"Authorization": "Bearer " + client.post(f"{P}/auth/demo-login").json()["access_token"]}
    refused = client.post(f"{P}/workspaces", headers=demo, json={"name": "More", "slug": "more"})
    assert refused.status_code == 403 and "demo" in refused.json()["detail"]


def test_our_own_codes_never_show_on_public_pages(client):
    register(client, university="University of Lagos", body_type="department_body", faculty="Law")
    wanted = "University of Lagos · Department body · Law"
    assert client.get(f"{P}/public/portal/acme").json()["workspace"]["description"] == wanted
    store.update_one("workspaces", {"slug": "acme"}, {"description": "University of Lagos · department_body"})  # made before this was fixed
    assert client.get(f"{P}/public/portal/acme").json()["workspace"]["description"] == "University of Lagos · Department body"
    assert client.get(f"{P}/workspaces/slug/acme").json()["description"] == "University of Lagos · Department body"


# --- The Verified badge ----------------------------------------------------------------------


@pytest.fixture
def reviewer(client, monkeypatch):
    monkeypatch.setenv("QUORUM_TEAM_EMAILS", "team@quorum.example, other@quorum.example")
    _, headers = register(client, "hq", "team@quorum.example")
    store.update_one("users", {"email": "team@quorum.example"}, {"email_verified": True})
    return Phone(client, headers, pw("hq")).headers


def ask(client, wid, headers):
    return client.post(f"{P}/workspaces/{wid}/verification", headers=headers,
                       json={"school": "University of Lagos", "proof": "Our faculty page names me as president.", "link": "https://unilag.example/exco"})


def badge(client, slug="acme"):
    return client.get(f"{P}/public/portal/{slug}").json()["workspace"]["verified"]


def test_a_checked_association_gets_the_badge(client, acme, reviewer):
    wid, headers = acme
    assert ask(client, wid, headers).json()["status"] == "pending" and not badge(client)
    row = client.get(f"{P}/verification", headers=reviewer).json()[0]
    assert (row["name"], row["owner_email"], row["status"]) == ("acme union", "owner@x.com", "pending")
    decision = {"approve": True, "name": row["name"], "slug": row["slug"]}
    assert client.post(f"{P}/verification/{wid}", headers=reviewer, json=decision).json()["status"] == "verified"
    assert badge(client) and client.get(f"{P}/workspaces/slug/acme").json()["verified"]
    assert store.find_one("notifications", {"workspace_id": wid}).title == "acme union is now verified"
    assert ask(client, wid, headers).status_code == 409
    # And it can be taken away.
    assert client.post(f"{P}/verification/{wid}", headers=reviewer, json={**decision, "approve": False}).status_code == 422
    client.post(f"{P}/verification/{wid}", headers=reviewer, json={**decision, "approve": False, "reason": "No longer in office."})
    assert not badge(client)
    assert client.get(f"{P}/workspaces/{wid}/verification", headers=headers).json()["reason"] == "No longer in office."


@pytest.mark.parametrize("change", [{"name": "Unilag Student Union"}, {"slug": "unilag-su"}])
def test_the_badge_does_not_follow_a_new_name_or_address(client, acme, reviewer, change):
    wid, headers = acme
    ask(client, wid, headers)
    client.post(f"{P}/verification/{wid}", headers=reviewer, json={"approve": True, "name": "acme union", "slug": "acme"})
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json=change)
    assert not badge(client, change.get("slug", "acme"))
    assert client.get(f"{P}/workspaces/{wid}/verification", headers=headers).json()["status"] == "changed"


def test_a_name_changed_during_the_review_is_not_approved(client, acme, reviewer):
    wid, headers = acme
    ask(client, wid, headers)
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"name": "Unilag Student Union"})
    assert client.post(f"{P}/verification/{wid}", headers=reviewer, json={"approve": True, "name": "acme union", "slug": "acme"}).status_code == 409


def test_only_the_team_can_review(client, acme, reviewer, monkeypatch):
    wid, headers = acme
    ask(client, wid, headers)
    decision = {"approve": True, "name": "acme union", "slug": "acme"}
    # Claiming a team address isn't enough without its inbox, nor is the inbox without two-step sign-in.
    _, claimed = register(client, "fake", "other@quorum.example")
    for who, expected in ((headers, 403), (claimed, 403), ({}, 401)):
        assert client.get(f"{P}/verification", headers=who).status_code == expected
        assert client.post(f"{P}/verification/{wid}", headers=who, json=decision).status_code == expected
    store.update_one("users", {"email": "other@quorum.example"}, {"email_verified": True})
    assert client.post(f"{P}/verification/{wid}", headers=claimed, json=decision).status_code == 403
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"verification": {"status": "verified"}, "verified": True, "name": "acme union"})
    member, _ = join(client, "acme", "m@x.com", role_of("acme", "core_member").id)
    assert ask(client, wid, member).status_code == 403
    assert not badge(client)
