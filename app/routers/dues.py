from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import models, schemas
from ..database import DESC, MongoStore, get_db
from ..pagination import PageParams, page_params
from ..payments import PaymentInitializationError, initialize_paystack_transaction, payment_callback_url
from ..rbac import require_workspace_permission
from .members import MEMBER_SORT, member_filter, members_out

router = APIRouter(prefix="/workspaces/{workspace_id}/dues-cycles", tags=["dues"])


@router.post("", response_model=schemas.DuesCycleOut)
def create_dues_cycle(
    workspace_id: int,
    payload: schemas.DuesCycleCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.manage")),
):
    if not db.find_by_id("workspaces", workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return db.insert("dues_cycles", {"workspace_id": workspace_id, **payload.model_dump()})


@router.get("", response_model=list[schemas.DuesCycleOut])
def list_dues_cycles(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.view")),
):
    return db.find_many("dues_cycles", {"workspace_id": workspace_id}, sort=[("created_at", DESC)])


OPEN_STATUSES = ["pending", "initiated"]  # recorded or started, not yet confirmed


def _member_ids(db: MongoStore, workspace_id: int) -> list[int]:
    return db.collection("workspace_members").distinct("id", {"workspace_id": workspace_id})


def _cycle_standing(db: MongoStore, workspace_id: int, cycle_id: int) -> tuple[set[int], dict[int, int]]:
    """Who has paid this cycle, and who has an unconfirmed payment (member id -> payment to confirm)."""
    base = {"workspace_id": workspace_id, "cycle_id": cycle_id, "member_id": {"$ne": None}}
    paid = set(db.collection("dues_payments").distinct("member_id", {**base, "status": "paid"}))
    pending: dict[int, int] = {}
    for payment in db.find_many("dues_payments", {**base, "status": {"$in": OPEN_STATUSES}}, sort=[("created_at", DESC), ("id", DESC)]):
        if payment.member_id not in paid:
            pending.setdefault(payment.member_id, payment.id)
    return paid, pending


@router.get("/summary", response_model=schemas.DuesSummaryOut)
def dues_summary(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.view")),
):
    """Totals for the dues page, so it doesn't need every member and payment."""
    member_ids = set(_member_ids(db, workspace_id))
    totals: dict[tuple[int, str], tuple[float, int]] = {}
    for row in db.collection("dues_payments").aggregate([
        {"$match": {"workspace_id": workspace_id}},
        {"$group": {"_id": {"cycle_id": "$cycle_id", "status": "$status"}, "amount": {"$sum": "$amount"}, "count": {"$sum": 1}}},
    ]):
        totals[(row["_id"]["cycle_id"], row["_id"]["status"])] = (float(row["amount"] or 0), int(row["count"]))

    cycles = []
    for cycle in db.find_many("dues_cycles", {"workspace_id": workspace_id}, sort=[("created_at", DESC)]):
        paid, pending = _cycle_standing(db, workspace_id, cycle.id)
        cycles.append(schemas.DuesCycleSummary(
            cycle_id=cycle.id,
            paid_members=len(paid & member_ids),
            pending_members=len(set(pending) & member_ids),
            collected=totals.get((cycle.id, "paid"), (0.0, 0))[0],
            expected=float(cycle.amount) * len(member_ids),
        ))
    return schemas.DuesSummaryOut(
        member_count=len(member_ids),
        total_collected=sum(amount for (_, status), (amount, _) in totals.items() if status == "paid"),
        paid_payments=sum(count for (_, status), (_, count) in totals.items() if status == "paid"),
        pending_payments=sum(count for (_, status), (_, count) in totals.items() if status in OPEN_STATUSES),
        cycles=cycles,
    )


@router.get("/{cycle_id}/roster", response_model=schemas.DuesRosterPage)
def dues_roster(
    workspace_id: int,
    cycle_id: int,
    status: str | None = Query(None, pattern="^(paid|pending|unpaid)$", description="Only members with this standing."),
    q: str | None = Query(None, max_length=120, description="Search by name or email."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("dues.view")),
):
    """Each member's standing for one cycle, unpaid first, then pending, then paid."""
    if not db.find_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id}):
        raise HTTPException(status_code=404, detail="Dues cycle not found")
    paid, pending = _cycle_standing(db, workspace_id, cycle_id)
    base = member_filter(db, workspace_id, q)
    segments = {
        "unpaid": {**base, "id": {"$nin": sorted(paid | set(pending))}},
        "pending": {**base, "id": {"$in": sorted(pending)}},
        "paid": {**base, "id": {"$in": sorted(paid)}},
    }
    counts = {key: db.count("workspace_members", query) for key, query in segments.items()}
    wanted = [status] if status else ["unpaid", "pending", "paid"]

    # Walk the segments in order, skipping `offset` rows and taking up to `limit`.
    memberships, skip, room = [], page.offset, page.limit
    for key in wanted:
        if room <= 0:
            break
        if skip >= counts[key]:
            skip -= counts[key]
            continue
        rows = db.find_many("workspace_members", segments[key], sort=MEMBER_SORT, limit=room, skip=skip)
        memberships += [(key, row) for row in rows]
        skip, room = 0, room - len(rows)

    show_email = "members.view" in membership.role.permissions
    people = {person.id: person for person in members_out(db, [row for _, row in memberships])}
    items = [
        schemas.DuesRosterEntry(
            member_id=row.id,
            full_name=people[row.id].full_name,
            email=people[row.id].email if show_email else None,
            status=key,
            pending_payment_id=pending.get(row.id),
        )
        for key, row in memberships
        if row.id in people
    ]
    return schemas.DuesRosterPage(
        items=items,
        total=sum(counts[key] for key in wanted),
        limit=page.limit,
        offset=page.offset,
        counts=schemas.DuesRosterCounts(all=sum(counts.values()), **counts),
    )


payments_router = APIRouter(prefix="/workspaces/{workspace_id}/dues-payments", tags=["dues"])


@payments_router.get("", response_model=schemas.Page[schemas.DuesPaymentOut])
def list_dues_payments(
    workspace_id: int,
    cycle_id: int | None = Query(None, description="Only payments for this cycle."),
    status: str | None = Query(None, pattern="^(paid|pending)$", description="paid, or pending (not yet confirmed)."),
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.view")),
):
    query: dict = {"workspace_id": workspace_id}
    if cycle_id is not None:
        query["cycle_id"] = cycle_id
    if status == "paid":
        query["status"] = "paid"
    elif status == "pending":
        query["status"] = {"$in": OPEN_STATUSES}
    payments = db.find_many("dues_payments", query, sort=[("created_at", DESC), ("id", DESC)], limit=page.limit, skip=page.offset)
    return schemas.Page(
        items=_payments_out(db, payments), total=db.count("dues_payments", query), limit=page.limit, offset=page.offset
    )


@router.post("/{cycle_id}/payments/manual", response_model=schemas.DuesPaymentOut, status_code=201)
def create_manual_payment(
    workspace_id: int,
    cycle_id: int,
    payload: schemas.DuesPaymentCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.manage")),
):
    cycle = db.find_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id})
    if not cycle:
        raise HTTPException(status_code=404, detail="Dues cycle not found")
    if payload.member_id is not None and not db.find_one(
        "workspace_members", {"workspace_id": workspace_id, "id": payload.member_id}
    ):
        raise HTTPException(status_code=404, detail="Member not found")
    if payload.mark_paid and "dues.confirm_payment" not in _membership.role.permissions:
        raise HTTPException(status_code=403, detail="You can record the payment, but confirming it needs the confirm-payments permission.")

    now = datetime.utcnow()
    payment = db.insert(
        "dues_payments",
        {
            "workspace_id": workspace_id,
            "cycle_id": cycle_id,
            "member_id": payload.member_id,
            "amount": payload.amount or cycle.amount,
            "method": payload.method,
            "gateway_ref": payload.gateway_ref,
            "receipt_url": payload.receipt_url,
            "status": "paid" if payload.mark_paid else ("pending" if payload.method == "manual" else "initiated"),
            "confirmed_by_user_id": _membership.user_id if payload.mark_paid else None,
            "confirmed_at": now if payload.mark_paid else None,
        },
    )
    if payload.mark_paid and payload.member_id is not None:
        db.update_one("workspace_members", {"id": payload.member_id, "workspace_id": workspace_id}, {"dues_status": "paid"})
    return _payment_out(db, payment)


@router.post("/{cycle_id}/payments/checkout", response_model=schemas.DuesPaymentCheckoutResponse, status_code=201)
def initialize_dues_checkout(
    workspace_id: int,
    cycle_id: int,
    payload: schemas.DuesPaymentCheckoutCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.manage")),
):
    cycle = db.find_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id})
    if not cycle:
        raise HTTPException(status_code=404, detail="Dues cycle not found")

    if not payload.member_id and not (payload.email or "").strip():
        raise HTTPException(status_code=422, detail="Choose a member (or enter a payer email) to create a payment link.")
    member = None
    if payload.member_id:
        member = db.find_one("workspace_members", {"workspace_id": workspace_id, "id": payload.member_id})
        if not member:
            raise HTTPException(status_code=404, detail="Member not found")

    user = db.find_by_id("users", member.user_id) if member else None
    email = payload.email or (user.email if user else None)
    amount = payload.amount or cycle.amount
    reference = f"QRM-DUES-{uuid4().hex[:14].upper()}"
    checkout = None
    if email:
        try:
            checkout = initialize_paystack_transaction(
                email=email,
                amount=amount,
                reference=reference,
                callback_url=payment_callback_url(f"/workspaces/{workspace_id}/dues"),
                metadata={"type": "dues_payment", "workspace_id": workspace_id, "cycle_id": cycle_id, "member_id": payload.member_id},
            )
        except PaymentInitializationError as exc:
            raise HTTPException(status_code=502, detail=f"Unable to initialize payment: {exc}") from exc

    payment = db.insert(
        "dues_payments",
        {
            "workspace_id": workspace_id,
            "cycle_id": cycle_id,
            "member_id": payload.member_id,
            "amount": amount,
            "method": "paystack" if checkout else "manual",
            "gateway_ref": reference,
            "receipt_url": None,
            "status": "initiated" if checkout else "pending",
            "confirmed_by_user_id": None,
            "confirmed_at": None,
        },
    )

    return schemas.DuesPaymentCheckoutResponse(
        payment=_payment_out(db, payment),
        payment_reference=reference,
        checkout_url=checkout.authorization_url if checkout else None,
        access_code=checkout.access_code if checkout else None,
    )


@payments_router.post("/{payment_id}/confirm", response_model=schemas.DuesPaymentOut)
def confirm_dues_payment(
    workspace_id: int,
    payment_id: int,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("dues.confirm_payment")),
):
    payment = db.find_one("dues_payments", {"workspace_id": workspace_id, "id": payment_id})
    if not payment:
        raise HTTPException(status_code=404, detail="Dues payment not found")

    payment["status"] = "paid"
    payment["confirmed_by_user_id"] = membership.user_id
    payment["confirmed_at"] = datetime.utcnow()
    db.save("dues_payments", payment)
    if payment.get("member_id"):
        db.update_one("workspace_members", {"id": payment.member_id, "workspace_id": workspace_id}, {"dues_status": "paid"})
    return _payment_out(db, payment)


def _payments_out(db: MongoStore, payments) -> list[schemas.DuesPaymentOut]:
    members = db.find_by_ids("workspace_members", (payment.get("member_id") for payment in payments))
    users = db.find_by_ids("users", (member.user_id for member in members.values()))
    return [
        _payment_out(db, payment, member_name=_member_name(members, users, payment.get("member_id")))
        for payment in payments
    ]


def _member_name(members: dict, users: dict, member_id: int | None) -> str | None:
    member = members.get(member_id) if member_id is not None else None
    user = users.get(member.user_id) if member else None
    return user.full_name if user else None


def _payment_out(db: MongoStore, payment: models.DuesPayment, *, member_name: str | None | bool = False) -> schemas.DuesPaymentOut:
    if member_name is False:
        member = db.find_by_id("workspace_members", payment.get("member_id"))
        user = db.find_by_id("users", member.user_id) if member else None
        member_name = user.full_name if user else None
    return schemas.DuesPaymentOut(
        id=payment.id,
        workspace_id=payment.workspace_id,
        cycle_id=payment.cycle_id,
        member_id=payment.get("member_id"),
        member_name=member_name,
        amount=payment.amount,
        method=payment.method,
        gateway_ref=payment.get("gateway_ref"),
        receipt_url=payment.get("receipt_url"),
        status=payment.status,
        confirmed_by_user_id=payment.get("confirmed_by_user_id"),
        confirmed_at=payment.get("confirmed_at"),
        created_at=payment.created_at,
    )
