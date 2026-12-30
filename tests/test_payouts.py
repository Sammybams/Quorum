"""Each association's online payments go to its own bank account."""

import json

import pytest

from app import payments
from app.database import store
from app.payments import PaymentProviderError, PaystackInitialization
from app.routers import payouts as payout_routes
from tests.helpers import Phone, pw

P = "/api/v1"
BANKS = [{"id": 1, "name": "First Test Bank", "code": "011"}, {"id": 2, "name": "Second Test Bank", "code": "022"}]


class World:
    pass


def register(client, slug, email):
    token = client.post(P + "/auth/register", json={"organization_name": f"{slug} union", "workspace_slug": slug, "admin_name": "Owner One", "admin_email": email, "password": pw("owner")}).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    wid = client.get(f"{P}/workspaces/slug/{slug}").json()["id"]
    return wid, headers


@pytest.fixture
def world(client, monkeypatch):
    w = World()
    w.wid, headers = register(client, "acme", "o@x.com")
    w.phone = Phone(client, headers, pw("owner"))
    w.headers = w.phone.headers
    w.url = f"{P}/workspaces/{w.wid}/payout-account"
    w.created, w.checkouts, w.emails = [], [], []

    def create(**kwargs):
        w.created.append(kwargs)
        return f"ACCT_{len(w.created)}"

    def init(**kwargs):
        w.checkouts.append(kwargs)
        return PaystackInitialization("https://checkout.example.test/x", "x", kwargs["reference"])

    monkeypatch.setattr(payments, "list_banks", lambda: BANKS)
    monkeypatch.setattr(payments, "resolve_account_name", lambda bank_code, account_number: None if account_number.startswith("9") else "ACME STUDENTS")
    monkeypatch.setattr(payments, "create_subaccount", create)
    monkeypatch.setattr(payments, "initialize_paystack_transaction", init)
    monkeypatch.setattr(payout_routes, "send_payout_change_email", lambda **kwargs: w.emails.append(kwargs))
    w.save = lambda number="0123456789", bank=1, password=pw("owner"), headers=None: client.put(
        w.url, json={"bank_id": bank, "account_number": number, "password": password, "code": w.phone.next_code()}, headers=headers or w.headers
    )
    w.status = lambda: client.get(w.url, headers=w.headers).json()
    return w


def member_and_cycle(client, w, wid=None, headers=None):
    wid, headers = wid or w.wid, headers or w.headers
    member = client.post(f"{P}/workspaces/{wid}/members", json={"full_name": "Ada Obi", "email": "ada@x.com", "role": "member"}, headers=headers).json()
    cycle = client.post(f"{P}/workspaces/{wid}/dues-cycles", json={"name": "2026 Levy", "amount": 3500}, headers=headers).json()
    return member, cycle


def test_owner_adds_an_account_and_only_the_last_digits_come_back(client, world):
    assert world.status()["ready"] is False
    r = client.post(world.url + "/check", json={"bank_id": 1, "account_number": "0123 456 789"}, headers=world.headers)
    assert r.json() == {"bank_name": "First Test Bank", "account_name": "ACME STUDENTS"}
    r = world.save()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ready"] and body["account_last4"] == "6789" and body["updated_by"] == "Owner One"
    assert "0123456789" not in r.text and "ACCT_" not in r.text
    assert world.created == [{"business_name": "acme union", "bank_code": "011", "account_number": "0123456789"}]
    assert len(world.emails) == 1 and "0123456789" not in world.emails[0]["what"]


@pytest.mark.parametrize("change, status", [
    ({"password": "wrong-password"}, 403), ({"number": "123"}, 422), ({"number": "9999999999"}, 422), ({"bank": 77}, 422),
])
def test_bad_details_change_nothing(client, world, change, status):
    assert world.save(**change).status_code == status
    assert store.count("payout_accounts") == 0 and world.created == [] and world.emails == []


def test_only_people_who_manage_billing_can_change_it(client, world):
    member_and_cycle(client, world)
    link = client.post(P + "/auth/register", json={"organization_name": "Other", "workspace_slug": "other", "admin_name": "Other Owner", "admin_email": "z@x.com", "password": pw("owner")}).json()
    stranger = {"Authorization": "Bearer " + link["access_token"]}
    assert world.save(headers=stranger).status_code == 403
    core = store.find_one("roles", {"workspace_id": world.wid, "key": "core_member"})
    stranger_user = store.find_one("users", {"email": "z@x.com"})
    store.insert("workspace_members", {"workspace_id": world.wid, "user_id": stranger_user.id, "role_id": core.id, "status": "active", "joined_at": stranger_user.created_at})
    assert world.save(headers=stranger).status_code == 403
    assert client.delete(world.url, headers=stranger).status_code == 403
    assert client.get(world.url + "/banks", headers=stranger).status_code == 403
    assert client.get(world.url, headers=stranger).status_code == 200


def test_new_details_get_a_new_payout_account_and_a_record(client, world):
    world.save()
    world.save()  # same details again: nothing new to create
    assert len(world.created) == 1
    world.save(number="0987654321", bank=2)
    account = store.find_one("payout_accounts", {"workspace_id": world.wid})
    assert account.subaccount_code == "ACCT_2" and store.count("payout_accounts") == 1
    assert [row["account_number"][-4:] for row in account.history] == ["6789", "6789", "4321"]


def test_each_association_is_paid_into_its_own_account(client, world):
    _, cycle = member_and_cycle(client, world)
    other_wid, other_headers = register(client, "beta", "b@x.com")
    _, other_cycle = member_and_cycle(client, world, other_wid, other_headers)
    pay = lambda slug, c: client.post(f"{P}/public/w/{slug}/dues/{c['id']}/checkout", json={"email": "ada@x.com"})

    assert pay("acme", cycle).status_code == 503 and world.checkouts == []  # nowhere to send it yet
    world.save()
    assert pay("acme", cycle).status_code == 201
    assert pay("beta", other_cycle).status_code == 503
    phone = Phone(client, other_headers, pw("owner"))
    details = {"bank_id": 2, "account_number": "0222222222", "password": pw("owner"), "code": phone.next_code()}
    client.put(f"{P}/workspaces/{other_wid}/payout-account", json=details, headers=phone.headers)
    assert pay("beta", other_cycle).status_code == 201
    assert [c["subaccount"] for c in world.checkouts] == ["ACCT_1", "ACCT_2"]
    assert client.get(f"{P}/public/w/acme/dues/{cycle['id']}").json()["paid_to"] == "ACME STUDENTS, First Test Bank"


def test_officer_links_and_donations_use_the_account_too(client, world):
    member, cycle = member_and_cycle(client, world)
    campaign = client.post(f"{P}/workspaces/{world.wid}/campaigns", json={"name": "New lab", "slug": "new-lab", "target_amount": 90000}, headers=world.headers)
    assert campaign.status_code in (200, 201), campaign.text
    donate = lambda: client.post(f"{P}/public/w/acme/donate/new-lab/submissions", json={"contributor_email": "d@x.com", "amount": 2000}).json()
    link = lambda: client.post(f"{P}/workspaces/{world.wid}/dues-cycles/{cycle['id']}/payments/checkout", json={"member_id": member["id"]}, headers=world.headers).json()
    assert donate()["checkout_url"] is None and link()["checkout_url"] is None and world.checkouts == []
    world.save()
    assert donate()["checkout_url"] and link()["checkout_url"]
    assert [c["subaccount"] for c in world.checkouts] == ["ACCT_1", "ACCT_1"]


def test_platform_fee(client, world, monkeypatch):
    _, cycle = member_and_cycle(client, world)
    world.save()
    for value, kobo in (("", 0), ("1.5", 5250), ("50", 0), ("nan", 0), ("-1", 0), ("lots", 0)):
        monkeypatch.setenv("PLATFORM_FEE_PERCENT", value)
        client.post(f"{P}/public/w/acme/dues/{cycle['id']}/checkout", json={"email": "ada@x.com"})
        assert world.checkouts[-1]["platform_fee_subunit"] == kobo, value


def test_turning_it_off(client, world):
    _, cycle = member_and_cycle(client, world)
    world.save()
    assert client.delete(world.url, headers=world.headers).json()["ready"] is False
    assert client.get(f"{P}/public/w/acme/dues/{cycle['id']}").json()["online_payments"] is False
    assert len(world.emails) == 2
    assert world.save().json()["ready"] is True and len(world.created) == 1  # back on, same account


def test_a_test_account_does_not_carry_over_to_the_live_key(client, world, monkeypatch):
    world.save()
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_live_x")
    assert world.status()["ready"] is False
    world.save()
    assert world.status()["ready"] is True and len(world.created) == 2


def test_without_a_key(client, world, monkeypatch):
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    assert world.status()["open"] is False
    assert world.save().status_code == 503


def test_provider_trouble_is_plain(client, world, monkeypatch):
    def broken(**kwargs):
        raise PaymentProviderError("secret provider detail", status=500)

    monkeypatch.setattr(payments, "create_subaccount", broken)
    r = world.save()
    assert r.status_code == 502 and "secret" not in r.text and store.count("payout_accounts") == 0


def test_requests_sent_to_the_provider(monkeypatch):
    seen = []

    class Reply:
        def __init__(self, data): self.data = data
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return json.dumps({"status": True, "data": self.data}).encode()

    def fake(request, timeout):
        seen.append(request)
        if "/bank/resolve" in request.full_url:
            return Reply({"account_name": " ACME "})
        if request.full_url.endswith("/subaccount"):
            return Reply({"subaccount_code": "ACCT_9"})
        return Reply({"authorization_url": "u", "access_code": "a", "reference": "r"})

    monkeypatch.setattr(payments, "urlopen", fake)
    assert payments.resolve_account_name(bank_code="011", account_number="0123456789") == "ACME"
    assert seen[-1].full_url.endswith("/bank/resolve?account_number=0123456789&bank_code=011")
    assert payments.create_subaccount(business_name="Acme", bank_code="011", account_number="0123456789") == "ACCT_9"
    assert json.loads(seen[-1].data) == {"business_name": "Acme", "settlement_bank": "011", "account_number": "0123456789", "percentage_charge": 0}
    payments.initialize_paystack_transaction(email="a@x.com", amount=3500, reference="r", subaccount="ACCT_9", platform_fee_subunit=5250)
    body = json.loads(seen[-1].data)
    assert (body["subaccount"], body["transaction_charge"], body["bearer"]) == ("ACCT_9", 5250, "subaccount")
    assert all(request.get_header("User-agent") for request in seen)
