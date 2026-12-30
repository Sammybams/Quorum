from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException


# Some providers' firewalls reject Python's default user agent.
_USER_AGENT = "payments-client/1.0"


class PaymentInitializationError(RuntimeError):
    pass


class PaymentProviderError(RuntimeError):
    """The provider refused a request or couldn't be reached. For logs, not for users."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class PaystackInitialization:
    authorization_url: str
    access_code: str
    reference: str


def amount_to_subunit(amount: float) -> int:
    return int(round(amount * 100))


def initialize_paystack_transaction(
    *,
    email: str,
    amount: float,
    reference: str,
    callback_url: str | None = None,
    metadata: dict | None = None,
    subaccount: str | None = None,
    platform_fee_subunit: int = 0,
) -> PaystackInitialization | None:
    secret_key = os.getenv("PAYSTACK_SECRET_KEY")
    if not secret_key:
        return None

    payload: dict[str, object] = {
        "email": email,
        "amount": str(amount_to_subunit(amount)),
        "reference": reference,
    }
    if callback_url:
        payload["callback_url"] = callback_url
    if metadata:
        payload["metadata"] = metadata
    if subaccount:
        payload["subaccount"] = subaccount
        payload["transaction_charge"] = platform_fee_subunit  # what Quorum keeps, in kobo
        payload["bearer"] = "subaccount"  # the provider's own fee comes out of the association's share

    request = Request(
        "https://api.paystack.co/transaction/initialize",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=15) as response:
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise PaymentInitializationError(detail or str(exc)) from exc
    except URLError as exc:
        raise PaymentInitializationError(str(exc.reason)) from exc

    data = json.loads(raw)
    if not data.get("status") or not data.get("data"):
        raise PaymentInitializationError(data.get("message") or "Paystack initialization failed")

    details = data["data"]
    return PaystackInitialization(
        authorization_url=details["authorization_url"],
        access_code=details["access_code"],
        reference=details["reference"],
    )


def refuse_online_reference(reference: str | None) -> None:
    """References starting QRM- belong to online payments. Typed onto another record, one could make the
    real payment's notice settle the wrong thing."""
    if (reference or "").strip().upper().startswith("QRM-"):
        raise HTTPException(status_code=422, detail="References starting with QRM- are only for online payments. Use the bank or receipt reference.")


def online_payments_enabled() -> bool:
    return bool(os.getenv("PAYSTACK_SECRET_KEY"))


def fetch_paystack_transaction(reference: str) -> dict | None:
    """Ask Paystack about one transaction. None when it can't be reached or doesn't know it."""
    secret_key = os.getenv("PAYSTACK_SECRET_KEY")
    if not secret_key:
        return None
    request = Request(
        f"https://api.paystack.co/transaction/verify/{quote(reference, safe='')}",
        headers={"Authorization": f"Bearer {secret_key}", "User-Agent": _USER_AGENT},
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):  # HTTPError and URLError are OSErrors
        return None
    data = payload.get("data")
    return data if payload.get("status") and isinstance(data, dict) else None


def paid_in_full(transaction: dict, expected_amount: float) -> bool:
    """Whether the amount Paystack reports covers what was owed, in naira."""
    try:
        currency = (transaction.get("currency") or "NGN").upper()
        return currency == "NGN" and int(transaction.get("amount")) >= amount_to_subunit(float(expected_amount))
    except (TypeError, ValueError):
        return False


def payment_callback_url(path: str | None = None) -> str | None:
    explicit = os.getenv("PAYSTACK_CALLBACK_URL")
    if explicit:
        return explicit

    app_url = os.getenv("PUBLIC_APP_URL") or os.getenv("NEXT_PUBLIC_APP_URL")
    if not app_url:
        return None

    suffix = path or "/payments/callback"
    return f"{app_url.rstrip('/')}/{suffix.lstrip('/')}"


def key_mode() -> str:
    return "live" if os.getenv("PAYSTACK_SECRET_KEY", "").startswith("sk_live_") else "test"


def _paystack(path: str, *, body: dict | None = None):
    """Call Paystack and return its `data`, or raise PaymentProviderError."""
    headers = {"User-Agent": _USER_AGENT, "Content-Type": "application/json"}
    secret_key = os.getenv("PAYSTACK_SECRET_KEY")
    if secret_key:
        headers["Authorization"] = f"Bearer {secret_key}"
    request = Request(
        f"https://api.paystack.co{path}", data=json.dumps(body).encode("utf-8") if body is not None else None, headers=headers
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise PaymentProviderError(exc.read().decode("utf-8", errors="replace")[:500], status=exc.code) from exc
    except (OSError, ValueError) as exc:
        raise PaymentProviderError(str(exc)) from exc
    if not payload.get("status"):
        raise PaymentProviderError(payload.get("message") or "Request refused")
    return payload.get("data")


_banks: tuple[float, list[dict]] | None = None


def list_banks() -> list[dict]:
    """Nigerian banks as {id, name, code}, sorted by name and remembered for a day."""
    global _banks
    if _banks is None or time.monotonic() - _banks[0] > 86_400:
        rows = _paystack("/bank?" + urlencode({"currency": "NGN"})) or []
        banks = [
            {"id": int(row["id"]), "name": str(row["name"]).strip(), "code": str(row["code"])}
            for row in rows
            if row.get("active") and not row.get("is_deleted")
        ]
        if not banks:
            raise PaymentProviderError("The bank list came back empty")
        _banks = (time.monotonic(), sorted(banks, key=lambda bank: bank["name"].lower()))
    return _banks[1]


def resolve_account_name(*, bank_code: str, account_number: str) -> str | None:
    """The name on a bank account, or None if the bank doesn't know the number."""
    try:
        data = _paystack("/bank/resolve?" + urlencode({"account_number": account_number, "bank_code": bank_code}))
    except PaymentProviderError as exc:
        if exc.status in (400, 404, 422):
            return None
        raise
    return ((data or {}).get("account_name") or "").strip() or None


def create_subaccount(*, business_name: str, bank_code: str, account_number: str) -> str:
    """Register a bank account to be paid directly. Returns its code."""
    data = _paystack(
        "/subaccount",
        # Quorum's fee, if any, is set on each payment (transaction_charge), so the standing share is 0.
        body={"business_name": business_name, "settlement_bank": bank_code, "account_number": account_number, "percentage_charge": 0},
    )
    code = (data or {}).get("subaccount_code")
    if not code:
        raise PaymentProviderError("No subaccount code in the reply")
    return code
