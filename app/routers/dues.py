from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import models, schemas
from ..database import DESC, MongoStore, get_db
from ..pagination import PageParams, page_params
from ..payments import refuse_online_reference
from ..payouts import CheckoutFailed, open_checkout
from ..dues_standing import OPEN_STATUSES, PAID, STARTED, cycle_standing
from ..owner_email import require_confirmed_owner
from ..rbac import require_workspace_permission
from ..utils.urls import app_base_url, dues_pay_path
from .members import MEMBER_SORT, member_filter

router = APIRouter(prefix="/workspaces/{workspace_id}/dues-cycles", tags=["dues"])


@router.post("", response_model=schemas.DuesCycleOut)
def create_dues_cycle(
    workspace_id: int,
    payload: schemas.DuesCycleCreate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("dues.manage")),
):
    if not db.find_by_id("workspaces", workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    require_confirmed_owner(db, workspace_id, membership.user_id)
    return db.insert("dues_cycles", {"workspace_id": workspace_id, **payload.model_dump()})


@router.get("", response_model=list[schemas.DuesCycleOut])
def list_dues_cycles(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.view")),
):
    return db.find_many("dues_cycles", {"workspace_id": workspace_id}, sort=[("created_at", DESC)])


CLOSED = "These dues are closed. Reopen them to take payments online."


@router.patch("/{cycle_id}", response_model=schemas.DuesCycleOut)
def update_dues_cycle(
    workspace_id: int,
    cycle_id: int,
    payload: schemas.DuesCycleUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.manage")),
):
    cycle = db.find_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id})
    if not cycle:
        raise HTTPException(status_code=404, detail="Dues not found")
    changes = payload.model_dump(exclude_unset=True)
    closed = changes.pop("closed", None)
    changes = {key: value for key, value in changes.items() if value is not None or key == "deadline"}
    # People who paid the old amount would still read as paid, and the totals would stop adding up.
    if changes.get("amount", cycle.amount) != cycle.amount and db.find_one(
        "dues_payments", {"workspace_id": workspace_id, "cycle_id": cycle_id, "status": {"$in": [PAID, *OPEN_STATUSES]}}
    ):
        raise HTTPException(
            status_code=409, detail="Payments are already recorded, so the amount can't change. Create new dues for a different amount."
        )
    if closed is not None and closed != bool(cycle.get("closed_at")):
        changes["closed_at"] = datetime.utcnow() if closed else None
    return db.update_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id}, changes) if changes else cycle


def _member_ids(db: MongoStore, workspace_id: int) -> list[int]:
    """Current members, not people who were removed."""
    return db.collection("workspace_members").distinct("id", {"workspace_id": workspace_id, "status": "active"})


@router.get("/summary", response_model=schemas.DuesSummaryOut)
def dues_summary(
    workspace_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("dues.view")),
):
    """Totals for the dues page, so it doesn't need every member and payment."""
    member_ids = set(_member_ids(db, workspace_id))
    everyone = set(db.collection("workspace_members").distinct("id", {"workspace_id": workspace_id}))
    totals: dict[tuple[int, str], tuple[float, int]] = {}
    for row in db.collection("dues_payments").aggregate([
        {"$match": {"workspace_id": workspace_id}},
        {"$group": {"_id": {"cycle_id": "$cycle_id", "status": "$status"}, "amount": {"$sum": "$amount"}, "count": {"$sum": 1}}},
    ]):
        totals[(row["_id"]["cycle_id"], row["_id"]["status"])] = (float(row["amount"] or 0), int(row["count"]))

    cycles = []
    for cycle in db.find_many("dues_cycles", {"workspace_id": workspace_id}, sort=[("created_at", DESC)]):
        paid, pending = cycle_standing(db, workspace_id, cycle.id)
        payers = (paid | set(pending)) & everyone  # someone removed later still paid, so they still count
        cycles.append(schemas.DuesCycleSummary(
            cycle_id=cycle.id,
            paid_members=len(paid & everyone),
            pending_members=len(set(pending) & everyone),
            collected=totals.get((cycle.id, "paid"), (0.0, 0))[0],
            expected=float(cycle.amount) * len(member_ids | payers),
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
    """Each member's standing for one cycle, unpaid first, then pending, then paid.

    People who were removed stay on it only for cycles they paid towards."""
    if not db.find_one("dues_cycles", {"workspace_id": workspace_id, "id": cycle_id}):
        raise HTTPException(status_code=404, detail="Dues cycle not found")
    paid, pending = cycle_standing(db, workspace_id, cycle_id)
    # Everyone in one query, sorted into standings here, instead of a count and a query for each standing.
    members = (
        db.collection("workspace_members")
        .find(member_filter(db, workspace_id, q), {"_id": 0, "id": 1, "user_id": 1, "status": 1})
        .sort(MEMBER_SORT)
    )
    segments: dict[str, list[dict]] = {"unpaid": [], "pending": [], "paid": []}
    for member in members:
        if member["id"] in paid:
            segments["paid"].append(member)
        elif member["id"] in pending:
            segments["pending"].append(member)
        elif member.get("status") == "active":
            segments["unpaid"].append(member)
    counts = {key: len(rows) for key, rows in segments.items()}
    wanted = [status] if status else list(segments)
    rows = [(key, member) for key in wanted for member in segments[key]][page.offset : page.offset + page.limit]

    show_email = "members.view" in membership.role.permissions
    users = db.find_by_ids("users", (member["user_id"] for _, member in rows))
    items = [
        schemas.DuesRosterEntry(
            member_id=member["id"],
            full_name=users[member["user_id"]].full_name,
            email=users[member["user_id"]].email if show_email else None,
            status=key,
            pending_payment_id=pending.get(member["id"]),
            is_former=member.get("status") != "active",
        )
        for key, member in rows
        if member["user_id"] in users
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
    query: dict = {"workspace_id": workspace_id, "status": {"$ne": STARTED}}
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

    refuse_online_reference(payload.gateway_ref)
    if payload.gateway_ref and db.find_one("dues_payments", {"gateway_ref": payload.gateway_ref}):
        raise HTTPException(status_code=409, detail="A payment with this reference is already recorded.")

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
    if cycle.get("closed_at"):
        raise HTTPException(status_code=409, detail=CLOSED)
    workspace = db.find_by_id("workspaces", workspace_id)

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
            checkout = open_checkout(
                db,
                workspace_id,
                email=email,
                amount=amount,
                reference=reference,
                callback_url=app_base_url() + dues_pay_path(workspace.slug, cycle_id),
                metadata={"type": "dues_payment", "workspace_id": workspace_id, "cycle_id": cycle_id, "member_id": payload.member_id},
            )
        except CheckoutFailed as exc:
            raise HTTPException(status_code=502, detail="We couldn't create a payment link right now. Try again in a few minutes.") from exc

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
