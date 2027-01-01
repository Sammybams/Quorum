"""Attacks on Quorum. Each test tries something a hostile visitor or member would, and passes when it fails.

Covers: becoming an admin, reading or changing another association's data, faking payments, malicious
links and text, oversized or impossible values, guessing passwords, and abusing the public demo.
"""

import hashlib
import hmac
import json
import re
import threading

import pytest
from fastapi.testclient import TestClient

from app import payouts
from app.database import store
from app.main import app
from app.rbac import OWNER_PERMISSIONS
from app.routers import integrations as integration_routes
from app.security import create_access_token, create_signed_token
from app.services import google
from tests.helpers import Phone, pw

P = "/api/v1"


def register(client, slug="acme", email="owner@x.com", **extra):
    body = {"organization_name": f"{slug} union", "workspace_slug": slug, "admin_name": "Owner One",
            "admin_email": email, "password": pw(slug), **extra}
    r = client.post(f"{P}/auth/register", json=body)
    assert r.status_code == 201, r.text
    return r.json(), {"Authorization": "Bearer " + r.json()["access_token"]}


def wid_of(slug):
    return store.find_one("workspaces", {"slug": slug}).id


def role_of(slug, key):
    return store.find_one("roles", {"workspace_id": wid_of(slug), "key": key})


def join(client, slug, email, role_id):
    """Put a person with an account straight into a workspace with this role; returns their headers."""
    user = store.insert("users", {"full_name": email.split("@")[0], "email": email, "phone": None, "password_hash": None, "email_verified": True})
    member = store.insert("workspace_members", {"workspace_id": wid_of(slug), "user_id": user.id, "role_id": role_id, "status": "active", "is_general_member": False})
    return {"Authorization": "Bearer " + create_access_token(str(user.id))}, member


@pytest.fixture
def acme(client):
    _, headers = register(client)
    return wid_of("acme"), headers


# --- Becoming an admin -----------------------------------------------------------------------


def test_extra_fields_at_sign_up_are_ignored(client, acme):
    wid, _ = acme
    data, _ = register(
        client, "evil", "evil@x.com", workspace_id=wid, role="owner", role_id=role_of("acme", "owner").id, role_key="owner",
        is_admin=True, is_superuser=True, permissions=["*"], email_verified=True, owner_user_id=1, id=1, status="active",
    )
    user = store.find_one("users", {"email": "evil@x.com"})
    assert [w["workspace_slug"] for w in data["workspaces"]] == ["evil"]
    assert store.count("workspace_members", {"workspace_id": wid}) == 1
    assert user.id != 1 and user.email_verified is False and "is_admin" not in user and "permissions" not in user


def test_extra_fields_cannot_overwrite_protected_values(client, acme):
    wid, headers = acme
    register(client, "beta", "beta@x.com")
    r = client.post(f"{P}/workspaces/{wid}/campaigns", headers=headers, json={
        "name": "Bus", "slug": "bus", "target_amount": 1000, "raised_amount": 999, "workspace_id": wid_of("beta"), "status": "closed"})
    assert r.status_code == 200, r.text
    assert (r.json()["raised_amount"], r.json()["workspace_id"], r.json()["status"]) == (0, wid, "active")
    r = client.post(f"{P}/public/w/acme/donate/bus/submissions", json={"amount": 50, "contributor_name": "A", "status": "confirmed", "method": "cash"})
    assert r.json()["contribution"]["status"] == "pending"
    r = client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"name": "New name", "owner_user_id": 999, "id": 5})
    assert r.status_code == 200 and store.find_one("workspaces", {"slug": "acme"}).owner_user_id != 999


def test_a_joining_member_cannot_choose_their_role(client, acme):
    wid, headers = acme
    token = client.post(f"{P}/workspaces/{wid}/invite-links", headers=headers, json={"role_id": role_of("acme", "core_member").id}).json()["token"]
    r = client.post(f"{P}/join/{token}/accept", json={
        "full_name": "New Person", "email": "new@x.com", "password": pw("new"), "role_id": role_of("acme", "owner").id, "role": "owner", "role_key": "owner"})
    assert r.status_code == 200 and r.json()["role_key"] == "core_member"


@pytest.mark.parametrize("path, body", [
    ("invitations", lambda role: {"email": "pal@x.com", "role_id": role}),
    ("invite-links", lambda role: {"role_id": role}),
    ("members", lambda role: {"full_name": "Pal", "email": "pal@x.com", "role": "owner"}),
])
def test_a_secretary_cannot_hand_out_a_stronger_role(client, acme, path, body, payments_closed):
    wid, owner = acme
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    url = f"{P}/workspaces/{wid}/{path}"
    assert client.post(url, headers=secretary, json=body(role_of("acme", "owner").id)).status_code == 403
    if path != "members":
        assert client.post(url, headers=secretary, json=body(role_of("acme", "core_member").id)).status_code == 201
        assert client.post(url, headers=owner, json=body(role_of("acme", "owner").id)).status_code == 201


def test_a_role_manager_cannot_promote_themself(client, acme):
    wid, owner = acme
    url = f"{P}/workspaces/{wid}/roles"
    hr = client.post(url, headers=owner, json={"name": "HR", "permissions": ["members.view", "roles.manage"]}).json()
    headers, member = join(client, "acme", "hr@x.com", hr["id"])
    assert client.patch(f"{url}/{hr['id']}", headers=headers, json={"permissions": OWNER_PERMISSIONS}).status_code == 403
    assert client.post(url, headers=headers, json={"name": "Boss", "permissions": OWNER_PERMISSIONS}).status_code == 403
    assert client.patch(f"{url}/{role_of('acme', 'owner').id}", headers=headers, json={"permissions": []}).status_code == 403
    boss = store.find_one("workspace_members", {"workspace_id": wid, "role_id": role_of("acme", "owner").id})
    r = client.post(f"{P}/workspaces/{wid}/members/{boss.id}/transfer-role", headers=headers,
                    json={"target_member_id": member.id, "role_id": role_of("acme", "owner").id, "outgoing_member_role_id": hr["id"]})
    assert r.status_code == 403
    assert store.find_by_id("workspace_members", boss.id).role_id == role_of("acme", "owner").id
    assert client.post(url, headers=owner, json={"name": "Odd", "permissions": ["everything"]}).status_code == 422


def test_an_invite_cannot_take_over_a_stronger_account(client, acme):
    """An owner who was imported has no password yet. A secretary sees invite links, so must not be able to set it."""
    wid, _ = acme
    join(client, "acme", "vp@x.com", role_of("acme", "owner").id)
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    token = client.post(f"{P}/workspaces/{wid}/invitations", headers=secretary,
                        json={"email": "vp@x.com", "role_id": role_of("acme", "core_member").id}).json()["token"]
    r = client.post(f"{P}/invites/{token}/accept", json={"full_name": "Hacker", "password": pw("hacker")})
    assert r.status_code == 409 and store.find_one("users", {"email": "vp@x.com"}).get("password_hash") is None


def invites_for(client, wid, owner, key):
    """An invitation to a new email and a join link, both for this role, made by the owner."""
    url, role_id = f"{P}/workspaces/{wid}", role_of("acme", key).id
    invitation = client.post(f"{url}/invitations", headers=owner, json={"email": f"{key}@new.com", "role_id": role_id})
    link = client.post(f"{url}/invite-links", headers=owner, json={"role_id": role_id})
    assert (invitation.status_code, link.status_code) == (201, 201)
    return invitation.json(), link.json()


def seen_by(client, wid, headers, invitation, link):
    """The same invitation and link, from every address that shows them."""
    url = f"{P}/workspaces/{wid}"
    listed = client.get(f"{url}/invitations", headers=headers).json()["items"]
    pending = client.get(f"{url}/invitations?status=pending", headers=headers).json()["items"]
    links = client.get(f"{url}/invite-links", headers=headers).json()
    return [*(row for row in listed + pending if row["id"] == invitation["id"]),
            client.get(f"{url}/invitations/{invitation['id']}", headers=headers).json(),
            *(row for row in links if row["id"] == link["id"])]


def test_a_secretary_cannot_read_the_way_in_to_a_stronger_role(client, acme, payments_closed):
    """Whoever holds the token can accept it with another account, so an owner's token would make them an owner."""
    wid, owner = acme
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    invitation, link = invites_for(client, wid, owner, "owner")
    rows = seen_by(client, wid, secretary, invitation, link)
    assert [(row["token"], row["role_name"]) for row in rows] == [(None, "Super Admin")] * 4
    assert rows[0]["email"] == "owner@new.com"  # still shown, so they can see who is invited
    for path in ("invitations", f"invitations/{invitation['id']}", "invite-links"):
        body = client.get(f"{P}/workspaces/{wid}/{path}", headers=secretary).text
        assert invitation["token"] not in body and link["token"] not in body
    # The owner still sees both, and the person invited can still use theirs.
    assert [row["token"] for row in seen_by(client, wid, owner, invitation, link)] == [invitation["token"]] * 3 + [link["token"]]
    r = client.post(f"{P}/invites/{invitation['token']}/accept", json={"full_name": "New Owner", "password": pw("new")})
    assert r.status_code == 200 and r.json()["role_key"] == "owner"


@pytest.mark.parametrize("key", ["secretary", "core_member"])
def test_a_secretary_can_still_share_invites_for_roles_they_may_give(client, acme, key):
    wid, owner = acme
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    invitation, link = invites_for(client, wid, owner, key)
    assert [row["token"] for row in seen_by(client, wid, secretary, invitation, link)] == [invitation["token"]] * 3 + [link["token"]]


def test_a_token_is_hidden_once_its_role_becomes_stronger(client, acme):
    wid, owner = acme
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    helper = client.post(f"{P}/workspaces/{wid}/roles", headers=owner, json={"name": "Helper", "permissions": ["members.view"]}).json()
    invitation, link = invites_for(client, wid, owner, helper["key"])
    assert all(row["token"] for row in seen_by(client, wid, secretary, invitation, link))
    r = client.patch(f"{P}/workspaces/{wid}/roles/{helper['id']}", headers=owner, json={"permissions": ["members.view", "dues.manage"]})
    assert r.status_code == 200
    assert [row["token"] for row in seen_by(client, wid, secretary, invitation, link)] == [None] * 4


def test_turning_off_a_stronger_link_does_not_reveal_it(client, acme, payments_closed):
    """A secretary may stop a leaked owner link: that only takes access away. The reply must not hand over the token."""
    wid, owner = acme
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    _, link = invites_for(client, wid, owner, "owner")
    r = client.delete(f"{P}/workspaces/{wid}/invite-links/{link['id']}", headers=secretary)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert r.json()["token"] is None and link["token"] not in r.text
    assert client.get(f"{P}/join/{link['token']}").status_code == 404


def test_tokens_cannot_be_forged_or_reused_after_a_password_reset(client, acme):
    wid, headers = acme
    good = headers["Authorization"].split()[1]
    body, signature = good.split(".")
    for bad in ("", "x", f"{body}.", f"{body[:-2]}xx.{signature}", create_signed_token("1", 600, {"type": "refresh"}),
                create_signed_token("1", 600, {"type": "password_reset"}), create_signed_token("1", -5, {"type": "access"})):
        assert client.get(f"{P}/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    stolen = {"Authorization": "Bearer " + create_signed_token("1", 600, {"type": "access", "iat": 1_700_000_000})}
    assert client.get(f"{P}/auth/me", headers=stolen).status_code == 200
    client.post(f"{P}/auth/forgot-password", json={"email": "owner@x.com"})
    token = store.find_one("password_reset_tokens", {}).token
    assert client.post(f"{P}/auth/reset-password", json={"token": token, "password": pw("fresh")}).status_code == 200
    assert client.get(f"{P}/auth/me", headers=stolen).status_code == 401
    assert client.post(f"{P}/auth/reset-password", json={"token": token, "password": pw("again")}).status_code == 400


# --- Every address in the API ----------------------------------------------------------------

PUBLIC = re.compile(r"/(auth/(register|login|demo-login|refresh-token|logout|forgot-password|reset-password|verify-email)|health|public/.*|webhooks/.*"
                    r"|invites/.*|join/.*|integrations/google/callback|workspaces/slug/\{slug\})$")


def every_route():
    routes = [(method.upper(), path) for path, methods in app.openapi()["paths"].items()
              if path != "/" for method in methods]  # "/" only says the API is running
    assert len(routes) > 100, "the list of addresses looks incomplete, so these checks would prove nothing"
    return routes


def fill(path, **ids):
    return re.sub(r"\{(\w+)\}", lambda m: str(ids.get(m[1], 1)), path)


def test_every_private_address_needs_a_sign_in(client, acme):
    open_doors = [(m, p) for m, p in every_route() if not PUBLIC.search(p)
                  and client.request(m, fill(p, slug="acme"), json={}).status_code not in (401, 403)]
    assert open_doors == []


def test_no_address_opens_another_associations_data(client, acme):
    wid, _ = acme
    _, stranger = register(client, "beta", "beta@x.com")
    open_doors = [(m, p) for m, p in every_route() if "{workspace_id}" in p or p.endswith("{slug}/overview")
                  if client.request(m, fill(p, slug="acme", workspace_id=wid), json={}, headers=stranger).status_code != 403]
    assert open_doors == []


def test_an_ordinary_member_cannot_change_anything(client, acme):
    wid, _ = acme
    member, _ = join(client, "acme", "m@x.com", role_of("acme", "core_member").id)
    # Their own RSVP, their own news, and their own tasks (someone else's is refused: see test_minutes_and_senders).
    allowed = {f"{P}/workspaces/{{workspace_id}}/{path}" for path in ("events/{event_id}/rsvp", "notifications/read", "tasks/{task_id}/status")}
    open_doors = [(m, p) for m, p in every_route() if m != "GET" and "{workspace_id}" in p and p not in allowed
                  and client.request(m, fill(p, workspace_id=wid), json={}, headers=member).status_code != 403]
    assert open_doors == []


def test_names_from_another_association_do_not_leak_through_tasks(client, acme):
    wid, headers = acme
    register(client, "beta", "secret@x.com")
    other = store.find_one("workspace_members", {"workspace_id": wid_of("beta")})
    r = client.post(f"{P}/workspaces/{wid}/tasks", headers=headers, json={"title": "Peek", "assigned_to_member_id": other.id})
    assert r.status_code == 404
    task = client.post(f"{P}/workspaces/{wid}/tasks", headers=headers, json={"title": "Peek"}).json()
    assert client.patch(f"{P}/workspaces/{wid}/tasks/{task['id']}", headers=headers, json={"assigned_to_member_id": other.id}).status_code == 404
    meeting = client.post(f"{P}/workspaces/{wid}/meetings", headers=headers, json={"title": "Exec", "scheduled_for": "2027-01-05 10:00"}).json()
    r = client.post(f"{P}/workspaces/{wid}/meetings/{meeting['id']}/action-items", headers=headers, json={"description": "Peek", "assigned_to_member_id": other.id})
    assert r.status_code == 404


# --- Payments --------------------------------------------------------------------------------


def signed(client, data, key="sk_test_x", event="charge.success"):
    raw = json.dumps({"event": event, "data": data}).encode()
    return client.post(f"{P}/webhooks/paystack", content=raw,
                       headers={"x-paystack-signature": hmac.new(key.encode(), raw, hashlib.sha512).hexdigest()})


@pytest.fixture
def owed(client, acme):
    """A dues payment and a donation, both started online and not yet paid."""
    wid, headers = acme
    cycle = client.post(f"{P}/workspaces/{wid}/dues-cycles", headers=headers, json={"name": "2027 dues", "amount": 5000}).json()
    store.insert("dues_payments", {"workspace_id": wid, "cycle_id": cycle["id"], "member_id": 1, "amount": 5000, "method": "paystack",
                                   "gateway_ref": "QRM-DUES-A", "status": "started"})
    client.post(f"{P}/workspaces/{wid}/campaigns", headers=headers, json={"name": "Bus", "slug": "bus", "target_amount": 1000})
    store.insert("contributions", {"workspace_id": wid, "campaign_id": 1, "stream_id": None, "amount": 700, "method": "paystack",
                                   "gateway_ref": "QRM-CAMP-A", "status": "pending"})
    return wid, headers, cycle["id"]


def test_fake_and_short_payments_are_refused(client, owed):
    paid = {"reference": "QRM-DUES-A", "amount": 500000, "currency": "NGN"}
    assert client.post(f"{P}/webhooks/paystack", json={"event": "charge.success", "data": paid}).status_code == 401
    assert signed(client, paid, key="guess").status_code == 401
    signed(client, {**paid, "amount": 100})
    signed(client, {**paid, "currency": "GHS"})
    signed(client, {**paid, "amount": None})
    signed(client, paid, event="charge.failed")
    assert store.find_one("dues_payments", {"gateway_ref": "QRM-DUES-A"}).status == "started"
    signed(client, paid)
    assert store.find_one("dues_payments", {"gateway_ref": "QRM-DUES-A"}).status == "paid"


def test_a_repeated_payment_notice_counts_once(client, owed):
    paid = {"reference": "QRM-CAMP-A", "amount": 70000, "currency": "NGN"}
    for _ in range(3):
        assert signed(client, paid).status_code == 200
    assert store.find_by_id("campaigns", 1).raised_amount == 700


def test_two_payment_notices_at_the_same_moment_count_once(client, owed, monkeypatch):
    """Hold both requests just after they read "pending", so they really do race."""
    from app.database import MongoStore

    gate, original = threading.Barrier(2, timeout=5), MongoStore.find_one

    def slow(self, collection, query):
        found = original(self, collection, query)
        if collection == "contributions" and query.get("gateway_ref"):
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                pass
        return found

    monkeypatch.setattr(MongoStore, "find_one", slow)
    paid = {"reference": "QRM-CAMP-A", "amount": 70000, "currency": "NGN"}
    threads = [threading.Thread(target=lambda: signed(TestClient(app), paid)) for _ in range(2)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert store.find_by_id("campaigns", 1).raised_amount == 700


def test_an_officer_cannot_type_a_reference_that_belongs_to_online_payments(client, owed):
    wid, headers, cycle = owed
    r = client.post(f"{P}/workspaces/{wid}/dues-cycles/{cycle}/payments/manual", headers=headers, json={"member_id": 1, "amount": 1, "gateway_ref": "qrm-camp-A"})
    assert r.status_code == 422
    r = client.post(f"{P}/workspaces/{wid}/campaigns/1/contributions/manual", headers=headers, json={"amount": 1, "gateway_ref": "QRM-DUES-B"})
    assert r.status_code == 422


def test_students_cannot_choose_what_they_pay(client, owed, monkeypatch):
    wid, _, cycle = owed
    asked = {}
    monkeypatch.setattr("app.routers.public_dues.ready_account", lambda db, w: True)

    def checkout(db, w, **kwargs):
        asked.update(kwargs)
        raise payouts.CheckoutFailed("stop here")

    monkeypatch.setattr("app.routers.public_dues.open_checkout", checkout)
    client.post(f"{P}/public/w/acme/dues/{cycle}/checkout", json={"email": "owner@x.com", "amount": 1, "callback_url": "https://evil.example", "status": "paid"})
    assert asked["amount"] == 5000 and "evil" not in asked["callback_url"]


# --- Malicious values, links, text and files --------------------------------------------------


@pytest.mark.parametrize("amount", ["1e999", "Infinity", "NaN", "-5", "0", "1e15"])
def test_impossible_amounts_are_refused(client, owed, amount):
    wid, headers, _ = owed
    json_type = {"Content-Type": "application/json"}
    r = client.post(f"{P}/public/w/acme/donate/bus/submissions", content='{"amount": %s}' % amount, headers=json_type)
    assert r.status_code == 422
    r = client.post(f"{P}/workspaces/{wid}/dues-cycles", content='{"name": "Dues", "amount": %s}' % amount, headers={**headers, **json_type})
    assert r.status_code == 422
    assert client.get(f"{P}/workspaces/{wid}/campaigns/1", headers=headers).status_code == 200


def test_oversized_text_is_refused(client, owed):
    big = "x" * 50_000
    url = f"{P}/public/w/acme/donate/bus/submissions"
    assert client.post(url, json={"amount": 5, "contributor_name": big}).status_code == 422
    assert client.post(url, json={"amount": 5, "contributor_email": big}).status_code == 422
    assert client.post(f"{P}/public/click", json={"link_id": 1, "user_agent": big}).status_code in (404, 422)
    assert client.post(f"{P}/auth/login", json={"email": "owner@x.com", "password": big}).status_code == 422
    assert client.post(url, json={"amount": 5, "contributor_name": "x" * 7_000_000}).status_code == 413
    # The same when the sender hides the size by streaming it.
    assert client.post(url, content=(b"x" * 1_000_000 for _ in range(8)), headers={"Content-Type": "application/json"}).status_code == 413


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,<script>1</script>", "file:///etc/passwd", " javascript:alert(1)",
                                 "https://quorum.example@evil.example/", "//evil.example", "https://"])
def test_dangerous_links_are_refused(client, owed, url):
    wid, headers, cycle = owed
    base = f"{P}/workspaces/{wid}"
    event = {"title": "Gala", "slug": "gala", "starts_at": "2027-01-05 10:00"}
    for path, body in [
        ("links", {"slug": "go", "destination_url": url}),
        ("events", {**event, "location_url": url}),
        ("events", {**event, "thumbnail_url": url}),
        ("meetings", {"title": "Exec", "scheduled_for": "2027-01-05 10:00", "virtual_link": url}),
        (f"dues-cycles/{cycle}/payments/manual", {"member_id": 1, "receipt_url": url}),
        ("campaigns/1/contributions/manual", {"amount": 5, "receipt_url": url}),
    ]:
        assert client.post(f"{base}/{path}", headers=headers, json=body).status_code == 422, path


def test_an_empty_value_cannot_break_a_page_for_everyone(client, acme):
    wid, headers = acme
    base = f"{P}/workspaces/{wid}"
    client.post(f"{base}/tasks", headers=headers, json={"title": "Task"})
    client.post(f"{base}/meetings", headers=headers, json={"title": "Exec", "scheduled_for": "2027-01-05 10:00"})
    assert client.patch(f"{base}/tasks/1", headers=headers, json={"title": None, "status": None, "priority": None}).status_code == 200
    assert client.patch(f"{base}/meetings/1", headers=headers, json={"title": None, "agenda": None, "scheduled_for": None}).status_code == 200
    assert client.patch(f"{base}/meetings/1/minutes", headers=headers, json={"decisions": None}).status_code == 200
    assert client.patch(base, headers=headers, json={"name": " \n\t "}).status_code == 422
    for path in ("/tasks", "/meetings", "/meetings/1", ""):
        assert client.get(base + path, headers=headers).status_code == 200, path


def test_spreadsheet_exports_cannot_run_formulas(client, acme):
    wid, headers = acme
    token = client.post(f"{P}/workspaces/{wid}/invite-links", headers=headers, json={"role_id": role_of("acme", "core_member").id}).json()["token"]
    formula = '=HYPERLINK("https://evil.example","Click")'
    assert client.post(f"{P}/join/{token}/accept", json={"full_name": formula, "email": "f@x.com", "password": pw("f")}).status_code == 200
    assert "'=HYPERLINK" in client.get(f"{P}/workspaces/{wid}/members/export", headers=headers).text
    budget = client.post(f"{P}/workspaces/{wid}/budgets", headers=headers, json={"name": 'Ọ̀rẹ́ "x"'}).json()
    client.post(f"{P}/workspaces/{wid}/budgets/{budget['id']}/lines", headers=headers, json={"name": "+1+cmd", "planned_amount": 10, "notes": "@SUM(1)"})
    r = client.get(f"{P}/workspaces/{wid}/budgets/{budget['id']}/export", headers=headers)
    assert r.status_code == 200 and "'+1+cmd" in r.text and "'@SUM" in r.text


def test_only_real_images_are_accepted_as_covers(client, acme):
    import base64

    wid, headers = acme
    event = client.post(f"{P}/workspaces/{wid}/events", headers=headers, json={"title": "Gala", "slug": "gala", "starts_at": "2027-01-05 10:00"}).json()
    url = f"{P}/workspaces/{wid}/events/{event['id']}/cover"
    script = base64.b64encode(b"<html><script>alert(1)</script></html>").decode()
    for kind in ("image/svg+xml", "text/html", "image/png", "application/pdf"):
        assert client.put(url, headers=headers, json={"data_url": f"data:{kind};base64,{script}"}).status_code == 422


def test_text_in_emails_cannot_add_headers_or_html(monkeypatch):
    from app import email

    sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "hello@quorum.example")
    monkeypatch.setattr(email, "_deliver", sent.append)
    email.send_announcement_email(to_email="a@x.com", full_name="A", workspace_name="Acme\r\nBcc: all@x.com", title="<b>Hi</b>\nX", body="<script>1</script>")
    message = sent[0]
    page = message.get_body(("html",)).get_content()
    assert message["Bcc"] is None and "\n" not in message["Subject"] and "<script>" not in page and "<b>" not in page


# --- Guessing, flooding and spam --------------------------------------------------------------


def test_an_invitation_is_not_a_side_door_for_guessing(client, acme):
    wid, headers = acme
    role = next(r["id"] for r in client.get(f"{P}/workspaces/{wid}/roles", headers=headers).json() if r["key"] == "core_member")
    token = client.post(f"{P}/workspaces/{wid}/invite-links", headers=headers, json={"role_id": role}).json()["token"]
    owner = client.get(f"{P}/workspaces/{wid}/members", headers=headers).json()["items"][0]["email"]

    def join(ip, i):
        return client.post(f"{P}/join/{token}/accept", headers={"X-Forwarded-For": ip},
                           json={"full_name": "Guesser", "email": owner, "password": pw(f"guess{i}")}).status_code

    codes = [join("9.9.9.9", i) for i in range(10)]
    assert codes[:8] == [401] * 8 and codes[8:] == [429] * 2
    assert client.post(f"{P}/auth/login", headers={"X-Forwarded-For": "9.9.9.9"},
                       json={"email": owner, "password": pw("guess")}).status_code == 429  # one shared count
    assert [join(f"8.8.{i}.1", i) for i in range(60)][-1] == 429  # many computers


def test_password_guessing_is_stopped_without_locking_the_owner_out(client, acme, monkeypatch):
    def attempt(ip, password):
        return client.post(f"{P}/auth/login", json={"email": "owner@x.com", "password": password}, headers={"cf-connecting-ip": ip}).status_code

    codes = [attempt("9.9.9.9", pw(f"guess{i}")) for i in range(10)]
    assert codes[-1] == 429
    assert attempt("1.1.1.1", pw("acme")) == 200  # the real owner, elsewhere
    codes = [attempt(f"8.8.{i}.1", pw(f"guess{i}")) for i in range(60)]
    assert codes[-1] == 429  # many computers guessing one account


def test_password_checks_inside_the_app_are_limited(client, acme):
    wid, headers = acme
    headers = Phone(client, headers, pw("acme")).headers
    url = f"{P}/workspaces/{wid}/transfer-ownership"
    codes = [client.post(url, headers=headers, json={"target_member_id": 1, "password": pw(f"g{i}")}).status_code for i in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_sign_ups_workspaces_and_links_are_limited(client, acme):
    wid, headers = acme
    codes = [client.post(f"{P}/auth/register", json={}).status_code for _ in range(3)]
    assert codes == [422] * 3
    codes = [client.post(f"{P}/auth/register", json={"organization_name": "Spam", "workspace_slug": f"spam{i}", "admin_name": "Sp",
             "admin_email": f"s{i}@x.com", "password": pw("s")}).status_code for i in range(12)]
    assert codes[-1] == 429
    codes = [client.post(f"{P}/workspaces", headers=headers, json={"name": "More", "slug": f"more{i}"}).status_code for i in range(12)]
    assert codes[-1] == 429
    codes = [client.post(f"{P}/workspaces/{wid}/links", headers=headers, json={"slug": f"go{i}", "destination_url": "https://x.com"}).status_code for i in range(32)]
    assert codes[-1] == 429


def test_unverified_accounts_cannot_use_quorum_to_send_spam(client, acme, monkeypatch):
    wid, headers = acme
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "hello@quorum.example")
    monkeypatch.setattr("app.email._deliver", lambda message: None)
    core = role_of("acme", "core_member").id
    invite = lambda who, i: client.post(f"{P}/workspaces/{wid}/invitations", headers=who, json={"email": f"v{i}@x.com", "role_id": core}).status_code
    assert invite(headers, 0) == 403, "the owner hasn't confirmed their email"
    store.update_one("users", {"email": "owner@x.com"}, {"email_verified": True})
    secretary, _ = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    store.update_one("users", {"email": "sec@x.com"}, {"email_verified": False})
    codes = [invite(secretary, i) for i in range(7)]
    assert codes[0] == 201 and codes[-1] == 403, "an officer who hasn't confirmed theirs gets a few"
    store.update_one("users", {"email": "owner@x.com"}, {"email_verified": False})
    news = {"title": "Buy now", "body": "Cheap things", "channels": ["in_app", "email"]}
    assert client.post(f"{P}/workspaces/{wid}/announcements", headers=headers, json=news).status_code == 403
    store.update_many("users", {}, {"email_verified": True})
    assert client.post(f"{P}/workspaces/{wid}/announcements", headers=headers, json=news).status_code == 201


@pytest.mark.parametrize("password", ["short", "password", "12345678", "aaaaaaaa"])
def test_weak_passwords_are_refused(client, password):
    r = client.post(f"{P}/auth/register", json={"organization_name": "Acme", "workspace_slug": "acme", "admin_name": "Ow", "admin_email": "o@x.com", "password": password})
    assert r.status_code == 422


@pytest.mark.parametrize("email", ["nope", "a@b", "a b@x.com", "a@x.com\nBcc: b@x.com", "<script>@x.com"])
def test_malformed_emails_are_refused(client, email):
    r = client.post(f"{P}/auth/register", json={"organization_name": "Acme", "workspace_slug": "acme", "admin_name": "Ow", "admin_email": email, "password": pw("o")})
    assert r.status_code == 422


# --- The public demo, Google, and what the server gives away ----------------------------------


def test_the_shared_demo_cannot_be_used_to_reach_other_people(client):
    r = client.post(f"{P}/auth/demo-login")
    headers, wid = {"Authorization": "Bearer " + r.json()["access_token"]}, wid_of(r.json()["workspace_slug"])
    base = f"{P}/workspaces/{wid}"
    role = store.find_one("roles", {"workspace_id": wid, "key": "core_member"}).id
    someone = store.find_one("workspace_members", {"workspace_id": wid, "role_id": role}).id
    for method, path, body in [
        ("POST", "/invitations", {"email": "stranger@x.com", "role_id": role}),
        ("POST", "/invite-links", {"role_id": role}),
        ("POST", "/members", {"full_name": "Stranger", "email": "stranger@x.com"}),
        ("POST", "/links", {"slug": "free-data", "destination_url": "https://evil.example"}),
        ("DELETE", f"/members/{someone}", None),
        ("PATCH", f"/members/{someone}", {"role_id": role}),
        ("PATCH", "", {"name": "Hacked"}),
        ("POST", "/roles", {"name": "Boss", "permissions": []}),
        ("POST", "/integrations/google/oauth/start", {}),
        ("DELETE", "/payout-account", None),
    ]:
        r = client.request(method, base + path, headers=headers, json=body)
        assert r.status_code == 403 and "demo" in r.json()["detail"], (method, path, r.text)
    for path in ("/invitations", "/invite-links", "/members", "/links", "/integrations"):
        assert client.get(base + path, headers=headers).status_code == 200, path
    assert client.post(f"{base}/tasks", headers=headers, json={"title": "Try a task"}).status_code == 201


def test_someone_elses_google_account_cannot_be_attached(client, acme, monkeypatch):
    """An attacker sends their own "connect Google" link to a victim, hoping the victim's Gmail lands in their workspace."""
    wid, attacker = acme
    _, victim = register(client, "beta", "victim@x.com")
    monkeypatch.setattr(integration_routes, "google_configured", lambda: True)
    monkeypatch.setattr(integration_routes, "build_google_authorization_url", lambda state: state)
    monkeypatch.setattr(integration_routes, "exchange_google_code", lambda code: google.GoogleTokenBundle(access_token="a", refresh_token="r", expires_at=None, scope="s"))
    monkeypatch.setattr(integration_routes, "get_google_profile", lambda access_token: google.GoogleUserProfile(email="victim@gmail.com", name="V"))
    state = client.post(f"{P}/workspaces/{wid}/integrations/google/oauth/start", headers=attacker, json={}).json()["authorization_url"]
    client.get(f"{P}/integrations/google/callback", params={"code": "victims-code", "state": state}, follow_redirects=False)
    assert store.count("integrations", {"workspace_id": wid}) == 0
    finish = {"code": "victims-code", "state": state}
    assert client.post(f"{P}/workspaces/{wid}/integrations/google/complete", headers=victim, json=finish).status_code == 403
    assert client.post(f"{P}/workspaces/{wid_of('beta')}/integrations/google/complete", headers=victim, json=finish).status_code == 400
    assert client.post(f"{P}/workspaces/{wid}/integrations/google/complete", headers=attacker, json=finish).status_code == 200


def test_answers_carry_protective_headers_and_no_stack_traces(client, acme):
    r = client.get(f"{P}/health")
    assert r.headers["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    r = client.post(f"{P}/auth/login", json={"email": {"$ne": None}, "password": {"$gt": ""}})
    assert r.status_code == 422 and "Traceback" not in r.text
    r = client.post(f"{P}/auth/register", json={"password": "my-secret-pass"})
    assert r.status_code == 422 and "my-secret-pass" not in r.text  # mistakes don't repeat what was typed


def test_the_api_listing_is_hidden_in_production():
    import os
    import subprocess
    import sys

    code = ("import mongomock, pymongo; pymongo.MongoClient = mongomock.MongoClient\n"
            "from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app)\n"
            "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json', '/api/v1/health')])")
    env = {**os.environ, "APP_ENV": "production", "APP_SECRET": "x" * 40}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip().endswith("[404, 404, 404, 200]"), out.stdout + out.stderr[-500:]


def test_old_member_records_do_not_let_a_stranger_in(client, acme):
    """Signing up with an email from an old member list must not grant that person's place until the email is proven."""
    wid, headers = acme
    store.insert("members", {"workspace_id": wid, "full_name": "Old Owner", "email": "old@x.com", "role": "owner"})
    register(client, "beta", "old@x.com")
    client.get(f"{P}/workspaces/{wid}/members", headers=headers)
    client.post(f"{P}/auth/login", json={"email": "old@x.com", "password": pw("beta"), "workspace_slug": "acme"})
    user = store.find_one("users", {"email": "old@x.com"})
    assert store.count("workspace_members", {"workspace_id": wid, "user_id": user.id}) == 0
