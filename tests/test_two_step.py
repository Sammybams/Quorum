"""Two-step sign-in, mostly as attacks: someone who has a password, or an open session, tries to get past the code."""

import base64
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import payments, two_step
from app.database import store
from app.main import app
from app.routers import payouts as payout_routes
from tests.helpers import Phone, clock, pw
from tests.test_security import P, join, register, role_of, wid_of

LOGIN = {"email": "owner@x.com", "password": pw("acme")}


@pytest.fixture
def phone(client):
    _, headers = register(client)
    return Phone(client, headers, pw("acme"))


@pytest.fixture
def emails(monkeypatch):
    sent = []
    monkeypatch.setattr(two_step, "send_two_step_email", lambda **kwargs: sent.append(kwargs["what"]))
    return sent


@pytest.fixture
def bank(monkeypatch):
    monkeypatch.setattr(payments, "list_banks", lambda: [{"id": 1, "name": "First Test Bank", "code": "011"}])
    monkeypatch.setattr(payments, "resolve_account_name", lambda bank_code, account_number: "ACME STUDENTS")
    monkeypatch.setattr(payments, "create_subaccount", lambda **kwargs: "ACCT_1")
    monkeypatch.setattr(payout_routes, "send_payout_change_email", lambda **kwargs: None)


def login(client, ip="1.1.1.1", **extra):
    return client.post(f"{P}/auth/login", json={**LOGIN, **extra}, headers={"cf-connecting-ip": ip})


def save_bank(client, headers, **extra):
    body = {"bank_id": 1, "account_number": "0123456789", "password": pw("acme"), **extra}
    return client.put(f"{P}/workspaces/{wid_of('acme')}/payout-account", headers=headers, json=body)


def hand_over(client, headers, member, **extra):
    body = {"target_member_id": member.id, "password": pw("acme"), **extra}
    return client.post(f"{P}/workspaces/{wid_of('acme')}/transfer-ownership", headers=headers, json=body)


def status(client, headers):
    return client.get(f"{P}/auth/two-step", headers=headers).json()


def test_codes_match_the_published_examples():
    """RFC 6238 appendix B, so any authenticator app agrees with ours."""
    secret = base64.b32encode(b"12345678901234567890").decode()
    for moment, code in ((59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")):
        assert two_step.code_at(secret, moment // 30) == code


# --- Turning it on ----------------------------------------------------------------------------


def test_turning_it_on_and_signing_in(client, emails):
    data, headers = register(client)
    assert status(client, headers) == {"on": False, "required": True, "available": True, "recovery_codes_left": 0,
                                       "confirm_email": None, "reviews_associations": False}
    phone = Phone(client, headers, pw("acme"))
    assert status(client, phone.headers) == {"on": True, "required": True, "available": True, "recovery_codes_left": 10,
                                       "confirm_email": None, "reviews_associations": False}
    assert len(set(phone.recovery)) == 10 and len(emails) == 1
    first = login(client)
    assert first.status_code == 200 and first.json() == {"code_needed": True}
    done = login(client, code=f" {phone.next_code()[:3]} {phone.code()[3:]} ")
    assert done.status_code == 200 and done.json()["workspace_slug"] == "acme" and done.json()["access_token"]


def test_it_stays_off_until_a_code_works(client):
    _, headers = register(client)
    url = f"{P}/auth/two-step"
    assert client.post(f"{url}/turn-on", headers=headers, json={"code": "123456"}).status_code == 409  # never started
    assert client.post(f"{url}/setup", headers=headers, json={"password": "wrong"}).status_code == 403
    setup = client.post(f"{url}/setup", headers=headers, json={"password": pw("acme")}).json()
    assert setup["app_link"] == f"otpauth://totp/Quorum%3Aowner%40x.com?secret={setup['secret']}&issuer=Quorum"
    assert client.post(f"{url}/turn-on", headers=headers, json={"code": "12"}).status_code == 403
    assert login(client).json().get("access_token")  # an unfinished set-up never locks anyone out
    store.update_one("two_step", {}, {"pending_until": store.find_one("users", {}).created_at})
    late = two_step.code_at(setup["secret"], clock.now // 30)
    assert client.post(f"{url}/turn-on", headers=headers, json={"code": late}).status_code == 409


def test_a_thief_who_is_already_in_is_signed_out(client):
    _, owner = register(client)
    thief = login(client).json()
    stolen = {"Authorization": "Bearer " + thief["access_token"]}
    time.sleep(1.1)  # sign-in times are whole seconds
    phone = Phone(client, owner, pw("acme"))
    assert client.get(f"{P}/auth/me", headers=stolen).status_code == 401
    assert client.post(f"{P}/auth/refresh-token", json={"refresh_token": thief["refresh_token"]}).status_code == 401
    assert client.get(f"{P}/auth/me", headers=phone.headers).status_code == 200
    fresh = client.post(f"{P}/auth/refresh-token", json={"refresh_token": phone.refresh_token}).json()
    assert fresh["workspace_slug"] == "acme"


def test_an_open_session_cannot_replace_or_remove_it(client, phone):
    url = f"{P}/auth/two-step"
    assert client.post(f"{url}/setup", headers=phone.headers, json={"password": pw("acme")}).status_code == 409
    for path in ("turn-off", "recovery-codes"):
        for body in ({"password": pw("acme"), "code": phone.wrong()}, {"password": "wrong", "code": phone.next_code()}, {"password": pw("acme"), "code": ""}):
            assert client.post(f"{url}/{path}", headers=phone.headers, json=body).status_code == 403
        assert client.post(f"{url}/{path}", headers=phone.headers, json={"password": pw("acme")}).status_code == 422
    assert status(client, phone.headers)["on"] is True


def test_the_secret_and_recovery_codes_are_not_readable_in_the_database(client, phone):
    saved = json.dumps(store.find_one("two_step", {}), default=str)
    assert phone.secret not in saved
    assert not any(code in saved or code.replace("-", "") in saved for code in phone.recovery)
    for path in ("/auth/two-step", "/auth/me"):
        assert phone.secret not in client.get(P + path, headers=phone.headers).text


def test_the_shared_demo_cannot_turn_it_on(client):
    headers = {"Authorization": "Bearer " + client.post(f"{P}/auth/demo-login").json()["access_token"]}
    client.post(f"{P}/workspaces", headers=headers, json={"name": "Side door", "slug": "side-door"})
    assert status(client, headers) == {"on": False, "required": False, "available": False, "recovery_codes_left": 0,
                                       "confirm_email": None, "reviews_associations": False}
    # Even if a password somehow got set on it.
    store.update_many("users", {}, {"password_hash": two_step_password()})
    for path, body in (("setup", {"password": pw("demo")}), ("turn-on", {"code": "123456"}), ("turn-off", {"password": pw("demo"), "code": "123456"}),
                       ("recovery-codes", {"password": pw("demo"), "code": "123456"})):
        r = client.post(f"{P}/auth/two-step/{path}", headers=headers, json=body)
        assert r.status_code == 403 and "demo" in r.json()["detail"], path
    assert store.count("two_step") == 0
    assert client.post(f"{P}/auth/demo-login").status_code == 200


def two_step_password():
    from app.security import hash_password

    return hash_password(pw("demo"))


# --- Signing in with only a stolen password ----------------------------------------------------


def test_a_password_alone_creates_no_session(client, phone):
    before = store.count("auth_sessions")
    for code in (None, "", "   ", phone.wrong(), "abcdef", "１２３４５６", "0" * 40, "AAAA-AAAA-AAAA-AAAA"):
        r = login(client, code=code, ip=f"2.2.2.{len(code or '')}")
        assert "token" not in r.text and r.json() != {}, code
    assert login(client, code={"$ne": None}).status_code == 422
    assert store.count("auth_sessions") == before


def test_a_wrong_password_never_mentions_the_code(client, phone):
    r = login(client, password=pw("guess"), code=phone.next_code())
    assert r.status_code == 401 and "code" not in r.text
    assert login(client, code=phone.code()).status_code == 200  # and doesn't use it up


def test_a_code_works_once_and_not_for_long(client, phone):
    code = phone.next_code()
    assert login(client, code=code).json()["access_token"]
    assert login(client, code=code).status_code == 403
    older, newer = phone.next_code(), phone.next_code()
    assert login(client, code=newer).status_code == 200
    assert login(client, code=older).status_code == 403  # seen over a shoulder, never used
    stale = phone.next_code()
    clock.now += 90
    assert login(client, code=stale).status_code == 403


def test_the_set_up_code_cannot_be_used_again(client, phone):
    assert login(client, code=phone.code()).status_code == 403


def test_the_same_code_sent_twice_at_once_works_once(client, phone, monkeypatch):
    """Hold both requests until each has read the record, so they really do race."""
    gate, original = threading.Barrier(2, timeout=5), two_step._matching_step

    def slow(secret, code):
        gate.wait()
        return original(secret, code)

    monkeypatch.setattr(two_step, "_matching_step", slow)
    code, results = phone.next_code(), []
    threads = [threading.Thread(target=lambda: results.append(login(TestClient(app), code=code).status_code)) for _ in range(2)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert sorted(results) == [200, 403]


def test_guessing_codes_is_stopped(client, phone):
    codes = [login(client, code=phone.wrong(), ip="9.9.9.9").status_code for _ in range(9)]
    assert codes[0] == 403 and codes[-1] == 429
    codes = [login(client, code=phone.wrong(), ip=f"8.8.{i}.1").status_code for i in range(25)]
    assert codes[-1] == 429  # many computers
    assert login(client, code=phone.next_code(), ip="1.2.3.4").status_code == 429  # even a right one now
    assert login(client, code=phone.recovery[0], ip="1.2.3.4").status_code == 200  # the owner still has a way in


def test_guesses_count_together_wherever_they_are_typed(client, phone):
    """A thief with an open session can't use the settings page for extra tries."""
    for i in range(20):
        login(client, code=phone.wrong(), ip=f"8.8.{i}.1")
    r = client.post(f"{P}/auth/two-step/turn-off", headers=phone.headers, json={"password": pw("acme"), "code": phone.next_code()})
    assert r.status_code == 429


def test_recovery_codes_work_once(client, phone, emails):
    typed = phone.recovery[3].lower().replace("-", " ")
    assert login(client, code=typed).json()["access_token"]
    assert login(client, code=phone.recovery[3]).status_code == 403
    assert status(client, phone.headers)["recovery_codes_left"] == 9 and "9 left" in emails[-1]
    r = client.post(f"{P}/auth/two-step/recovery-codes", headers=phone.headers, json={"password": pw("acme"), "code": phone.next_code()})
    assert len(r.json()["recovery_codes"]) == 10
    assert login(client, code=phone.recovery[4]).status_code == 403  # the old list is dead
    assert login(client, code=r.json()["recovery_codes"][0]).status_code == 200


def test_one_persons_codes_do_not_open_another_account(client, phone):
    _, headers = register(client, "beta", "beta@x.com")
    other = Phone(client, headers, pw("beta"))
    assert login(client, code=other.next_code()).status_code == 403
    assert login(client, code=other.recovery[0]).status_code == 403


def test_a_password_reset_does_not_skip_the_code(client, phone):
    client.post(f"{P}/auth/forgot-password", json={"email": "owner@x.com"})
    token = store.find_one("password_reset_tokens", {}).token
    r = client.post(f"{P}/auth/reset-password", json={"token": token, "password": pw("fresh")})
    assert r.status_code == 200 and "access_token" not in r.text
    assert login(client, password=pw("fresh")).json() == {"code_needed": True}
    assert login(client, password=pw("fresh"), code=phone.next_code()).json()["access_token"]


@pytest.mark.parametrize("kind", ["join", "invites"])
def test_an_invitation_does_not_skip_the_code(client, phone, kind):
    _, beta = register(client, "beta", "beta@x.com")
    wid, role = wid_of("beta"), role_of("beta", "core_member").id
    path, body = ("invite-links", {"role_id": role}) if kind == "join" else ("invitations", {"email": "owner@x.com", "role_id": role})
    token = client.post(f"{P}/workspaces/{wid}/{path}", headers=beta, json=body).json()["token"]
    before = store.count("auth_sessions")

    def accept(**extra):
        return client.post(f"{P}/{kind}/{token}/accept", json={"full_name": "Owner One", **LOGIN, **extra})

    assert accept().json() == {"code_needed": True}
    assert accept(code=phone.wrong()).status_code == 403
    assert store.count("workspace_members", {"workspace_id": wid}) == 1 and store.count("auth_sessions") == before
    r = accept(code=phone.next_code())
    assert r.json()["workspace_slug"] == "beta" and r.json()["access_token"]


# --- Money and ownership ----------------------------------------------------------------------


def test_changing_the_bank_account_needs_a_fresh_code(client, phone, bank):
    assert save_bank(client, phone.headers).status_code == 403
    assert save_bank(client, phone.headers, code=phone.wrong()).status_code == 403
    assert save_bank(client, phone.headers, code=phone.recovery[0]).status_code == 403  # a found list of recovery codes can't move money
    used = phone.next_code()
    login(client, code=used)
    assert save_bank(client, phone.headers, code=used).status_code == 403
    assert store.count("payout_accounts") == 0
    code = phone.next_code()
    assert save_bank(client, phone.headers, code=code, password="wrong").status_code == 403
    assert save_bank(client, phone.headers, code=code, account_number="12").status_code == 422
    assert save_bank(client, phone.headers, code=code).status_code == 200  # mistakes elsewhere didn't use it up
    assert save_bank(client, phone.headers, code=code).status_code == 403


def test_handing_over_ownership_needs_a_fresh_code(client, phone):
    _, member = join(client, "acme", "next@x.com", role_of("acme", "secretary").id)
    for extra in ({}, {"code": phone.wrong()}, {"code": phone.recovery[0]}, {"code": phone.code()}):
        assert hand_over(client, phone.headers, member, **extra).status_code == 403
    assert store.find_by_id("workspace_members", member.id).role_id != role_of("acme", "owner").id
    assert hand_over(client, phone.headers, member, code=phone.next_code()).status_code == 200


def test_people_who_control_money_need_it_once_payments_are_open(client, bank, monkeypatch):
    _, headers = register(client)
    _, member = join(client, "acme", "next@x.com", role_of("acme", "core_member").id)
    plain, _ = join(client, "acme", "plain@x.com", role_of("acme", "core_member").id)
    for r in (save_bank(client, headers), save_bank(client, headers, code="123456"), hand_over(client, headers, member)):
        assert r.status_code == 403 and "Turn on two-step sign-in" in r.json()["detail"]
    assert store.count("payout_accounts") == 0
    assert status(client, headers)["required"] is True and status(client, plain)["required"] is False
    # Not while payments are closed: the pilot carries on as before.
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    assert status(client, headers)["required"] is False
    assert hand_over(client, headers, member).status_code == 200


def test_whoever_has_it_on_is_asked_even_while_payments_are_closed(client, phone, monkeypatch):
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    _, member = join(client, "acme", "next@x.com", role_of("acme", "secretary").id)
    assert hand_over(client, phone.headers, member).status_code == 403
    assert hand_over(client, phone.headers, member, code=phone.next_code()).status_code == 200


def test_turning_it_off(client, phone, bank, emails):
    r = client.post(f"{P}/auth/two-step/turn-off", headers=phone.headers, json={"password": pw("acme"), "code": phone.recovery[0]})  # lost phone
    assert r.status_code == 200 and store.count("two_step") == 0 and "turned off" in emails[-1]
    assert login(client).json()["access_token"]
    assert save_bank(client, phone.headers).status_code == 403  # still needed for money
    again = Phone(client, phone.headers, pw("acme"))
    assert again.secret != phone.secret and login(client, code=phone.recovery[1]).status_code == 403


def test_if_the_saved_secret_becomes_unreadable_nobody_gets_in_with_a_guess(client, phone):
    """Changing APP_SECRET does this. Recovery codes still work."""
    store.update_one("two_step", {}, {"secret_encrypted": "garbage"})
    assert login(client, code=phone.next_code()).status_code == 403
    assert login(client, code=phone.recovery[0]).status_code == 200


# --- Making someone else an owner, to get round the code -----------------------------------------


@pytest.fixture
def grants(client, phone):
    """Every way to give someone a role that controls money. Each call returns the reply."""
    wid = wid_of("acme")
    base, owner, core = f"{P}/workspaces/{wid}", role_of("acme", "owner").id, role_of("acme", "core_member").id
    _, pal = join(client, "acme", "pal@x.com", core)
    _, other = join(client, "acme", "other@x.com", core)
    helper = client.post(f"{base}/roles", headers=phone.headers, json={"name": "Helper", "permissions": ["members.view"]}).json()
    _, boss = join(client, "acme", "boss@x.com", owner)

    def send(method, path, **body):
        return lambda **extra: client.request(method, f"{base}/{path}", headers=phone.headers, json={**body, **extra})

    return {
        "change role": send("PATCH", f"members/{pal.id}", role_id=owner),
        "swap roles": send("POST", f"members/{boss.id}/transfer-role", target_member_id=other.id, role_id=owner),
        "swap roles, fallback": send("POST", f"members/{pal.id}/transfer-role", target_member_id=other.id, role_id=core, outgoing_member_role_id=owner),
        "add": send("POST", "members", full_name="New Pal", email="new@x.com", role="owner"),
        "invite": send("POST", "invitations", email="friend@x.com", role_id=owner),
        "join link": send("POST", "invite-links", role_id=owner),
        "bank access": send("PATCH", f"roles/{helper['id']}", permissions=["members.view", "billing.manage"]),
        "ownership access": send("PATCH", f"roles/{helper['id']}", permissions=["members.view", "ownership.transfer"]),
    }


GRANTS = ["change role", "swap roles", "swap roles, fallback", "add", "invite", "join link", "bank access", "ownership access"]


def powers():
    """Who holds, or could pick up, a role that controls money."""
    roles = [r.id for r in store.find_many("roles", {"permissions": {"$in": sorted(two_step.SENSITIVE)}})]
    where = {"role_id": {"$in": roles}}
    return sorted(roles), [store.count(name, where) for name in ("workspace_members", "invitations", "invite_links")], store.count("users")


@pytest.mark.parametrize("way", GRANTS)
def test_an_open_session_cannot_give_anyone_control_of_money(client, phone, grants, way):
    before = powers()
    for code in (None, phone.wrong(), phone.code(), phone.recovery[0]):  # none, wrong, already used, recovery
        assert grants[way](code=code).status_code == 403, code
    assert powers() == before
    assert grants[way](code=phone.next_code()).status_code in (200, 201)
    assert powers() != before


@pytest.mark.parametrize("way", GRANTS)
def test_giving_control_of_money_needs_it_on_once_payments_are_open(client, phone, grants, way, monkeypatch):
    client.post(f"{P}/auth/two-step/turn-off", headers=phone.headers, json={"password": pw("acme"), "code": phone.next_code()})
    r = grants[way]()
    assert r.status_code == 403 and "Turn on two-step sign-in" in r.json()["detail"]
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    assert grants[way]().status_code in (200, 201)  # the pilot carries on as before


def test_ordinary_roles_need_no_code(client, phone):
    base = f"{P}/workspaces/{wid_of('acme')}"
    secretary = role_of("acme", "secretary").id
    _, pal = join(client, "acme", "pal@x.com", role_of("acme", "core_member").id)
    for method, path, body in (("PATCH", f"members/{pal.id}", {"role_id": secretary}), ("POST", "invite-links", {"role_id": secretary}),
                               ("POST", "invitations", {"email": "a@x.com", "role_id": secretary}), ("POST", "members", {"full_name": "Ada", "email": "b@x.com"}),
                               ("POST", "roles", {"name": "Treasurer", "permissions": ["billing.manage"]})):  # nobody has a new role yet
        assert client.request(method, f"{base}/{path}", headers=phone.headers, json=body).status_code in (200, 201), path
    treasurer = role_of("acme", "treasurer").id
    r = client.patch(f"{base}/roles/{treasurer}", headers=phone.headers, json={"name": "Finance", "permissions": ["billing.manage", "dues.view"]})
    assert r.status_code == 200  # it already had the bank account
    assert client.patch(f"{base}/members/{pal.id}", headers=phone.headers, json={"role_id": treasurer}).status_code == 403


def test_an_open_session_cannot_pick_up_an_owner_link_made_earlier(client, phone, grants):
    invitation, link = grants["invite"](code=phone.next_code()).json(), grants["join link"](code=phone.next_code()).json()
    assert invitation["token"] and link["token"]  # shown once, to whoever typed the code
    base = f"{P}/workspaces/{wid_of('acme')}"
    for path in ("invitations", f"invitations/{invitation['id']}", "invite-links"):
        r = client.get(f"{base}/{path}", headers=phone.headers)
        assert r.status_code == 200 and invitation["token"] not in r.text and link["token"] not in r.text
    assert client.get(f"{P}/invites/{invitation['token']}").status_code == 200  # still works for the person invited
