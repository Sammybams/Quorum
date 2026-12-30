"""Where each association's online payments go.

Every association adds its own bank account, which becomes a "subaccount" with the payment provider.
Checkouts name that subaccount, so the money is paid out to the association and never passes through
Quorum's own bank account. Without a payout account, nothing can be paid online.

Changing the bank account creates a new subaccount instead of editing the old one, so payments
already made stay tied to the account they were made to.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

from . import payments
from .database import MongoStore
from .payments import PaymentInitializationError, PaystackInitialization, amount_to_subunit

logger = logging.getLogger(__name__)

PROVIDER = "paystack"
MAX_PLATFORM_FEE_PERCENT = 10.0


class CheckoutFailed(RuntimeError):
    """The payment provider refused or couldn't be reached. The cause is logged, never shown."""


def platform_fee_percent() -> float:
    """Quorum's share of each online payment. Off unless PLATFORM_FEE_PERCENT is set."""
    try:
        value = float(os.getenv("PLATFORM_FEE_PERCENT") or 0)
    except ValueError:
        logger.warning("PLATFORM_FEE_PERCENT is not a number; charging no fee")
        return 0.0
    if not 0 <= value <= MAX_PLATFORM_FEE_PERCENT:  # also false for NaN
        logger.warning("PLATFORM_FEE_PERCENT must be 0 to %s; charging no fee", MAX_PLATFORM_FEE_PERCENT)
        return 0.0
    return value


def ready_account(db: MongoStore, workspace_id: int):
    """The association's payout account if it can take payments now, else None."""
    if not payments.online_payments_enabled():
        return None
    account = db.find_one("payout_accounts", {"workspace_id": workspace_id})
    # Subaccounts made with a test key don't exist for the live key (and the other way round).
    if account and account.active and account.provider == PROVIDER and account.mode == payments.key_mode():
        return account
    return None


def open_checkout(
    db: MongoStore, workspace_id: int, *, email: str, amount: float, reference: str, callback_url: str | None, metadata: dict
) -> PaystackInitialization | None:
    """Start an online payment to the association. None when it has nowhere to receive the money."""
    account = ready_account(db, workspace_id)
    if account is None:
        return None
    try:
        return payments.initialize_paystack_transaction(
            email=email,
            amount=amount,
            reference=reference,
            callback_url=callback_url,
            metadata=metadata,
            subaccount=account.subaccount_code,
            platform_fee_subunit=round(amount_to_subunit(amount) * platform_fee_percent() / 100),
        )
    except (PaymentInitializationError, OSError, ValueError, KeyError) as exc:
        logger.warning("Checkout %s failed: %s", reference, exc)
        raise CheckoutFailed("The payment provider couldn't start this payment.") from exc


def clean_account_number(value: str) -> str | None:
    digits = re.sub(r"[\s-]", "", value)
    return digits if re.fullmatch(r"[0-9]{10}", digits) else None


def save_account(db: MongoStore, workspace, bank: dict, account_number: str, account_name: str, user_id: int):
    """Switch the association's payouts to this bank account. Returns the saved record."""
    mode = payments.key_mode()
    current = db.find_one("payout_accounts", {"workspace_id": workspace.id})
    unchanged = (
        current
        and current.provider == PROVIDER
        and current.mode == mode
        and current.bank_code == bank["code"]
        and current.account_number == account_number
    )
    code = current.subaccount_code if unchanged else payments.create_subaccount(
        business_name=workspace.name, bank_code=bank["code"], account_number=account_number
    )
    now = datetime.utcnow()
    details = {
        "provider": PROVIDER,
        "mode": mode,
        "subaccount_code": code,
        "bank_code": bank["code"],
        "bank_name": bank["name"],
        "account_number": account_number,
        "account_name": account_name,
        "active": True,
        "updated_by_user_id": user_id,
        "updated_at": now,
    }
    entry = {**details, "changed_at": now, "changed_by_user_id": user_id}
    db.collection("payout_accounts").update_one(
        {"workspace_id": workspace.id},
        {"$set": details, "$push": {"history": entry}, "$setOnInsert": {"id": db.next_id("payout_accounts"), "created_at": now}},
        upsert=True,
    )
    return db.find_one("payout_accounts", {"workspace_id": workspace.id})
