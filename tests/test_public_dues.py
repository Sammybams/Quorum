"""Students paying their own dues from the shared link."""

import hashlib
import hmac
import json

import pytest

from app import payments
from app.database import store
from app.payments import PaymentInitializationError, PaystackInitialization
from app.routers import public_dues
from tests.helpers import pw

P = "/api/v1"


@pytest.fixture
def org(client, monkeypatch):
    monkeypatch.setenv("APP_URL", "https://app.example.test")
    token = client.post(P + "/auth/register", json={"organization_name": "Acme Union", "workspace_slug": "acme", "admin_name": "Owner One", "admin_email": "o@x.com", "password": pw("owner")}).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    wid = client.get(P + "/workspaces/slug/acme").json()["id"]
    member = client.post(P + f"/workspaces/{wid}/members", json={"full_name": "Ada Obi", "email": "ada@x.com", "role": "member"}, headers=headers).json()
    cycle = client.post(P + f"/workspaces/{wid}/dues-cycles", json={"name": "2026 Levy", "amount": 3500}, headers=headers).json()
    calls = []

    def fake_init(**kwargs):
        calls.append(kwargs)
        return PaystackInitialization("https://checkout.example.test/abc", "abc", kwargs["reference"])

    monkeypatch.setattr(payments, "initialize_paystack_transaction", fake_init)
    store.insert("payout_accounts", {"workspace_id": wid, "provider": "paystack", "mode": "test", "subaccount_code": "ACCT_acme", "bank_code": "058", "bank_name": "Test Bank", "account_number": "0123456789", "account_name": "ACME UNION", "active": True})
    monkeypatch.setattr(public_dues, "fetch_paystack_transaction", lambda reference: None)

    class Org:
        base = f"{P}/public/w/acme/dues/{cycle['id']}"
        admin = f"{P}/workspaces/{wid}"

    Org.headers, Org.wid, Org.member, Org.cycle, Org.calls = headers, wid, member, cycle, calls
    Org.pay = staticmethod(lambda email="ada@x.com": client.post(Org.base + "/checkout", json={"email": email}))
    Org.roster = staticmethod(lambda: client.get(f"{Org.admin}/dues-cycles/{cycle['id']}/roster", headers=headers).json())
    Org.receipt = staticmethod(lambda: client.get(f"{Org.base}/receipts/{calls[-1]['reference']}"))
    return Org


def webhook(client, reference, amount, currency="NGN"):
    raw = json.dumps({"event": "charge.success", "data": {"reference": reference, "amount": amount, "currency": currency}}).encode()
    signature = hmac.new(b"sk_test_x", raw, hashlib.sha512).hexdigest()
    return client.post(P + "/webhooks/paystack", content=raw, headers={"x-paystack-signature": signature})


def status_of(org, name="Ada Obi"):
    return next(row["status"] for row in org.roster()["items"] if row["full_name"] == name)


def test_page_shows_the_dues_but_no_members(client, org):
    body = client.get(org.base).json()
    assert body["cycle_name"] == "2026 Levy" and body["amount"] == 3500 and body["online_payments"] is True
    assert "Ada" not in json.dumps(body)


def test_cycle_must_belong_to_the_workspace(client, org):
    client.post(P + "/auth/register", json={"organization_name": "Other Org", "workspace_slug": "other", "admin_name": "Other Owner", "admin_email": "z@x.com", "password": pw("owner")})
    assert client.get(f"{P}/public/w/other/dues/{org.cycle['id']}").status_code == 404
    assert client.get(f"{P}/public/w/acme/dues/9999").status_code == 404


def test_checkout_charges_the_cycle_amount_and_returns_to_the_page(client, org):
    r = client.post(org.base + "/checkout", json={"email": " ADA@x.com ", "amount": 1})
    assert r.status_code == 201 and r.json() == {"checkout_url": "https://checkout.example.test/abc"}
    call = org.calls[0]
    assert call["amount"] == 3500 and call["email"] == "ada@x.com"
    assert call["callback_url"] == f"https://app.example.test/acme/pay/{org.cycle['id']}"


def test_unknown_email_is_turned_away_before_paying(client, org):
    r = org.pay("stranger@x.com")
    assert r.status_code == 404 and "member list" in r.json()["detail"]
    assert org.calls == [] and store.count("dues_payments") == 0


def test_abandoned_checkout_does_not_look_like_a_payment(client, org):
    assert org.pay().status_code == 201
    assert status_of(org) == "unpaid"
    assert client.get(org.admin + "/dues-payments", headers=org.headers).json()["total"] == 0
    assert client.get(org.admin + "/dues-cycles/summary", headers=org.headers).json()["pending_payments"] == 0
    assert org.pay().status_code == 201  # they can come back and try again


def test_webhook_marks_the_member_paid_once(client, org):
    org.pay()
    reference = org.calls[0]["reference"]
    assert webhook(client, reference, 350000).json()["status"] == "processed"
    first = store.find_one("dues_payments", {"gateway_ref": reference})
    webhook(client, reference, 350000)
    assert store.find_one("dues_payments", {"gateway_ref": reference}).confirmed_at == first.confirmed_at
    assert status_of(org) == "paid"
    summary = client.get(org.admin + "/dues-cycles/summary", headers=org.headers).json()
    assert summary["total_collected"] == 3500 and summary["paid_payments"] == 1
    assert org.pay().status_code == 409  # no paying twice
    receipt = org.receipt().json()
    assert receipt["status"] == "paid" and receipt["member_name"] == "Ada Obi" and receipt["paid_at"]


@pytest.mark.parametrize("transaction, expected", [
    ({"status": "success", "amount": 350000, "currency": "NGN"}, "paid"),
    ({"status": "success", "amount": 100, "currency": "NGN"}, "pending"),
    ({"status": "success", "amount": 350000, "currency": "USD"}, "pending"),
    ({"status": "abandoned", "amount": 350000, "currency": "NGN"}, "pending"),
    (None, "pending"),
])
def test_receipt_checks_with_the_provider_without_a_webhook(client, org, monkeypatch, transaction, expected):
    org.pay()
    monkeypatch.setattr(public_dues, "fetch_paystack_transaction", lambda reference: transaction)
    assert org.receipt().json()["status"] == expected
    assert status_of(org) == ("paid" if expected == "paid" else "unpaid")


def test_receipt_needs_a_checkout_reference(client, org):
    client.post(f"{org.admin}/dues-cycles/{org.cycle['id']}/payments/manual", json={"member_id": org.member["id"], "method": "cash", "gateway_ref": "001", "mark_paid": True}, headers=org.headers)
    assert client.get(org.base + "/receipts/001").status_code == 404
    assert client.get(org.base + "/receipts/QRM-DUES-NOPE").status_code == 404


def test_provider_failure_is_plain_and_leaves_nothing_behind(client, org, monkeypatch):
    def broken(**kwargs):
        raise PaymentInitializationError("error code: 1010 secret detail")

    monkeypatch.setattr(payments, "initialize_paystack_transaction", broken)
    r = org.pay()
    assert r.status_code == 502 and "1010" not in r.text
    assert store.count("dues_payments") == 0


def test_online_payment_off_without_a_key(client, org, monkeypatch):
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    assert client.get(org.base).json()["online_payments"] is False
    assert org.pay().status_code == 503 and store.count("dues_payments") == 0


def test_attempts_are_limited_per_email(client, org):
    assert [org.pay("guess@x.com").status_code for _ in range(11)][-1] == 429


def test_officer_payment_link_returns_to_the_receipt_page(client, org):
    r = client.post(f"{org.admin}/dues-cycles/{org.cycle['id']}/payments/checkout", json={"member_id": org.member["id"]}, headers=org.headers)
    assert r.status_code == 201
    assert org.calls[0]["callback_url"] == f"https://app.example.test/acme/pay/{org.cycle['id']}"
    assert org.receipt().status_code == 200


def test_requests_do_not_use_the_default_python_user_agent(monkeypatch):
    """Paystack's firewall answers 403 (error 1010) to Python's default one."""
    seen = []

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return json.dumps({"status": True, "data": {"authorization_url": "u", "access_code": "a", "reference": "r", "status": "success"}}).encode()

    monkeypatch.setattr(payments, "urlopen", lambda request, timeout: seen.append(request) or Reply())
    payments.initialize_paystack_transaction(email="a@x.com", amount=10, reference="r")
    assert payments.fetch_paystack_transaction("r") == {"authorization_url": "u", "access_code": "a", "reference": "r", "status": "success"}
    assert len(seen) == 2 and all(request.get_header("User-agent") for request in seen)
