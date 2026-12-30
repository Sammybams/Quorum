"""The page where students pay their own dues. No sign-in.

The payer is identified by the email their association has on file. Nothing here lists members or
shows a name for an email; a name only appears on a receipt, which needs the payment's reference.
"""

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import schemas
from ..database import MongoStore, get_db
from ..dues_standing import PAID, STARTED, settle_dues_payment
from ..payments import (
    PaymentInitializationError,
    fetch_paystack_transaction,
    initialize_paystack_transaction,
    online_payments_enabled,
    paid_in_full,
)
from ..rate_limit import enforce
from ..utils.urls import app_base_url, dues_pay_path

router = APIRouter(prefix="/public/w/{workspace_slug}/dues/{cycle_id}", tags=["public"])
logger = logging.getLogger(__name__)

UNAVAILABLE = "Online payment isn't available right now. Try again in a few minutes, or pay your association directly."


def _cycle_or_404(db: MongoStore, workspace_slug: str, cycle_id: int):
    workspace = db.find_one("workspaces", {"slug": workspace_slug})
    cycle = db.find_one("dues_cycles", {"workspace_id": workspace.id, "id": cycle_id}) if workspace else None
    if not cycle:
        raise HTTPException(status_code=404, detail="Dues not found")
    return workspace, cycle


@router.get("", response_model=schemas.PublicDuesOut)
def get_public_dues(workspace_slug: str, cycle_id: int, db: MongoStore = Depends(get_db)):
    workspace, cycle = _cycle_or_404(db, workspace_slug, cycle_id)
    return schemas.PublicDuesOut(
        workspace_name=workspace.name,
        workspace_slug=workspace.slug,
        cycle_id=cycle.id,
        cycle_name=cycle.name,
        amount=cycle.amount,
        deadline=cycle.get("deadline"),
        online_payments=online_payments_enabled(),
    )


@router.post("/checkout", response_model=schemas.PublicDuesCheckoutOut, status_code=201)
def start_dues_checkout(
    request: Request,
    workspace_slug: str,
    cycle_id: int,
    payload: schemas.PublicDuesCheckoutCreate,
    db: MongoStore = Depends(get_db),
):
    email = payload.email.strip().lower()
    # Generous per network because a whole campus can share one address; tight per email.
    enforce(request, "dues-pay", limit=100, window=3600, message="Too many attempts from this network. Try again later.")
    enforce(request, "dues-pay-email", limit=10, window=3600, key=f"{workspace_slug}:{email}")
    workspace, cycle = _cycle_or_404(db, workspace_slug, cycle_id)
    if not online_payments_enabled():
        raise HTTPException(status_code=503, detail=UNAVAILABLE)

    user = db.find_one("users", {"email": email})
    member = db.find_one("workspace_members", {"workspace_id": workspace.id, "user_id": user.id}) if user else None
    if not member:
        raise HTTPException(
            status_code=404,
            detail=f"That email isn't on {workspace.name}'s member list. Check the spelling, or ask an officer which email they have for you.",
        )
    if db.find_one("dues_payments", {"workspace_id": workspace.id, "cycle_id": cycle.id, "member_id": member.id, "status": PAID}):
        raise HTTPException(status_code=409, detail=f"{cycle.name} is already paid for this email. You don't need to pay again.")

    # Saved before the checkout opens, so money can never arrive for a payment we don't know about.
    reference = f"QRM-DUES-{uuid4().hex[:20].upper()}"
    payment = db.insert(
        "dues_payments",
        {
            "workspace_id": workspace.id,
            "cycle_id": cycle.id,
            "member_id": member.id,
            "amount": cycle.amount,
            "method": "paystack",
            "gateway_ref": reference,
            "receipt_url": None,
            "status": STARTED,
            "confirmed_by_user_id": None,
            "confirmed_at": None,
        },
    )
    try:
        checkout = initialize_paystack_transaction(
            email=email,
            amount=cycle.amount,
            reference=reference,
            callback_url=app_base_url() + dues_pay_path(workspace.slug, cycle.id),
            metadata={"type": "dues_payment", "workspace_id": workspace.id, "cycle_id": cycle.id, "member_id": member.id},
        )
    except (PaymentInitializationError, OSError, ValueError, KeyError) as exc:
        logger.warning("Dues checkout failed for payment %s: %s", payment.id, exc)
        checkout = None
    if checkout is None:
        db.delete_one("dues_payments", {"id": payment.id, "status": STARTED})
        raise HTTPException(status_code=502, detail=UNAVAILABLE)
    return schemas.PublicDuesCheckoutOut(checkout_url=checkout.authorization_url)


@router.get("/receipts/{reference}", response_model=schemas.PublicDuesReceiptOut)
def get_dues_receipt(request: Request, workspace_slug: str, cycle_id: int, reference: str, db: MongoStore = Depends(get_db)):
    """The payer's receipt. Checks with Paystack itself, so it doesn't depend on the webhook arriving."""
    enforce(request, "dues-receipt", limit=600, window=3600)
    workspace, cycle = _cycle_or_404(db, workspace_slug, cycle_id)
    query = {"workspace_id": workspace.id, "cycle_id": cycle.id, "gateway_ref": reference}
    # Only checkout references are unguessable; an officer's typed reference (e.g. "001") isn't.
    payment = db.find_one("dues_payments", query) if reference.startswith("QRM-DUES-") else None
    if not payment:
        raise HTTPException(status_code=404, detail="We couldn't find a payment with this reference.")

    if payment.status != PAID:
        transaction = fetch_paystack_transaction(reference)
        if transaction and transaction.get("status") == "success" and paid_in_full(transaction, payment.amount):
            settle_dues_payment(db, payment)
            payment = db.find_one("dues_payments", query)

    member = db.find_by_id("workspace_members", payment.get("member_id"))
    user = db.find_by_id("users", member.user_id) if member else None
    paid = payment.status == PAID
    return schemas.PublicDuesReceiptOut(
        status="paid" if paid else "pending",
        reference=reference,
        workspace_name=workspace.name,
        cycle_name=cycle.name,
        member_name=user.full_name if user else None,
        amount=payment.amount,
        paid_at=payment.get("confirmed_at") if paid else None,
    )
