"""Where each member stands on dues.

A member's standing always refers to the workspace's current dues cycle (the newest one), worked
out from that cycle's payments. It used to be a stored "paid" flag that was set once and never
reset, so everyone who paid last session still read as paid when a new cycle opened.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from .database import DESC, MongoStore

OPEN_STATUSES = ["pending", "initiated"]  # recorded or started, not yet confirmed
# A student opened the online checkout but no money has arrived. Many are abandoned, so these stay
# out of the roster, the ledger and the totals until the payment provider confirms them.
STARTED = "started"

PAID = "paid"
PENDING = "pending"
UNPAID = "unpaid"
NO_CYCLE = "none"  # the workspace hasn't started collecting dues


def current_cycle(db: MongoStore, workspace_id: int):
    """The newest dues cycle, or None."""
    cycles = db.find_many("dues_cycles", {"workspace_id": workspace_id}, sort=[("created_at", DESC), ("id", DESC)], limit=1)
    return cycles[0] if cycles else None


def cycle_standing(db: MongoStore, workspace_id: int, cycle_id: int) -> tuple[set[int], dict[int, int]]:
    """Who has paid this cycle, and who has an unconfirmed payment (member id -> payment to confirm)."""
    base = {"workspace_id": workspace_id, "cycle_id": cycle_id, "member_id": {"$ne": None}}
    # One query for both: each trip to the database is slow, and this runs on every click of the roster's filters.
    payments = list(
        db.collection("dues_payments")
        .find({**base, "status": {"$in": [PAID, *OPEN_STATUSES]}}, {"_id": 0, "id": 1, "member_id": 1, "status": 1})
        .sort([("created_at", DESC), ("id", DESC)])
    )
    paid = {payment["member_id"] for payment in payments if payment["status"] == PAID}
    pending: dict[int, int] = {}
    for payment in payments:
        if payment["member_id"] not in paid:
            pending.setdefault(payment["member_id"], payment["id"])
    return paid, pending


def settle_dues_payment(db: MongoStore, payment) -> None:
    """Mark a payment as paid online. Safe to repeat: the webhook and the receipt page may both call it."""
    db.collection("dues_payments").update_one(
        {"id": payment.id, "status": {"$ne": PAID}},
        {"$set": {"status": PAID, "method": "paystack", "confirmed_at": datetime.utcnow()}},
    )


class CurrentStanding:
    """Standing for the current cycle, loaded once and looked up per member."""

    def __init__(self, db: MongoStore, workspace_id: int):
        self.cycle = current_cycle(db, workspace_id)
        if self.cycle is None:
            self.paid: set[int] = set()
            self.pending: dict[int, int] = {}
        else:
            self.paid, self.pending = cycle_standing(db, workspace_id, self.cycle.id)

    def of(self, member_id: int) -> str:
        if self.cycle is None:
            return NO_CYCLE
        if member_id in self.paid:
            return PAID
        if member_id in self.pending:
            return PENDING
        return UNPAID

    def count_paid(self, member_ids: Iterable[int]) -> int:
        return len(self.paid & set(member_ids))
