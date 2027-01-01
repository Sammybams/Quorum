"""The bank account an association's online payments go to."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import payments, schemas, two_step
from ..database import MongoStore, get_db
from ..email import send_payout_change_email
from ..jobs import run_in_background
from ..payouts import clean_account_number, platform_fee_percent, ready_account, save_account
from ..rate_limit import RateLimited, hit, wait_text
from ..owner_email import require_confirmed_owner
from ..rbac import require_workspace_permission
from ..security import verify_password

router = APIRouter(prefix="/workspaces/{workspace_id}/payout-account", tags=["payouts"])
logger = logging.getLogger(__name__)

MANAGE = "billing.manage"
NOT_OPEN = "Online payments aren't open on Quorum yet, so there's no bank account to add for now."
UNREACHABLE = "We couldn't reach the bank service. Try again in a few minutes."


def _limit(scope: str, key: str, limit: int) -> None:
    try:
        hit(scope, key, limit, 3600)
    except RateLimited as exc:
        raise HTTPException(status_code=429, detail=f"Too many attempts. Try again in {wait_text(exc.retry_after)}.") from exc


def _out(db: MongoStore, workspace_id: int, membership) -> schemas.PayoutAccountOut:
    account = db.find_one("payout_accounts", {"workspace_id": workspace_id})
    if account and not account.active:
        account = None
    editor = db.find_by_id("users", account.updated_by_user_id) if account else None
    return schemas.PayoutAccountOut(
        open=payments.online_payments_enabled(),
        ready=ready_account(db, workspace_id) is not None,
        bank_name=account.bank_name if account else None,
        account_name=account.account_name if account else None,
        account_last4=account.account_number[-4:] if account else None,
        updated_by=editor.full_name if editor else None,
        updated_at=account.updated_at if account else None,
        platform_fee_percent=platform_fee_percent(),
        can_manage=MANAGE in membership.role.permissions,
    )


def _verified(bank_id: int, account_number: str) -> tuple[dict, str, str]:
    """The bank, the cleaned account number, and the name the bank has for it."""
    if not payments.online_payments_enabled():
        raise HTTPException(status_code=503, detail=NOT_OPEN)
    number = clean_account_number(account_number)
    if not number:
        raise HTTPException(status_code=422, detail="Enter the 10-digit account number.")
    try:
        bank = next((item for item in payments.list_banks() if item["id"] == bank_id), None)
        if not bank:
            raise HTTPException(status_code=422, detail="Choose a bank from the list.")
        name = payments.resolve_account_name(bank_code=bank["code"], account_number=number)
    except payments.PaymentProviderError as exc:
        logger.warning("Account check failed: %s", exc)
        raise HTTPException(status_code=502, detail=UNREACHABLE) from exc
    if not name:
        raise HTTPException(status_code=422, detail=f"We couldn't find that account at {bank['name']}. Check the bank and the number.")
    return bank, number, name


@router.get("", response_model=schemas.PayoutAccountOut)
def get_payout_account(
    workspace_id: int, db: MongoStore = Depends(get_db), membership=Depends(require_workspace_permission("dues.view"))
):
    return _out(db, workspace_id, membership)


@router.get("/banks", response_model=list[schemas.BankOut])
def get_banks(workspace_id: int, _membership=Depends(require_workspace_permission(MANAGE))):
    try:
        return payments.list_banks()
    except payments.PaymentProviderError as exc:
        logger.warning("Bank list failed: %s", exc)
        raise HTTPException(status_code=502, detail=UNREACHABLE) from exc


@router.post("/check", response_model=schemas.BankAccountCheckOut)
def check_bank_account(
    workspace_id: int, payload: schemas.BankAccountIn, membership=Depends(require_workspace_permission(MANAGE))
):
    """The account holder's name, so the officer can confirm it before saving."""
    _limit("payout-check", str(membership.user_id), 20)
    bank, _number, name = _verified(payload.bank_id, payload.account_number)
    return schemas.BankAccountCheckOut(bank_name=bank["name"], account_name=name)


@router.put("", response_model=schemas.PayoutAccountOut)
def set_payout_account(
    request: Request,
    workspace_id: int,
    payload: schemas.PayoutAccountUpdate,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission(MANAGE)),
):
    # Whoever controls this controls the money, so neither an unlocked laptop nor a stolen password is enough.
    require_confirmed_owner(db, workspace_id, membership.user_id)
    two_step.require_set_up(db, membership.user_id)
    _limit("payout-save", str(membership.user_id), 10)
    user = db.find_by_id("users", membership.user_id)
    if not user or not verify_password(payload.password, user.get("password_hash")):
        raise HTTPException(status_code=403, detail="That password isn't right.")
    bank, number, name = _verified(payload.bank_id, payload.account_number)
    two_step.confirm(request, db, user, payload.code)  # last, so a mistake above doesn't use up the code
    workspace = db.find_by_id("workspaces", workspace_id)
    try:
        account = save_account(db, workspace, bank, number, name, user.id)
    except payments.PaymentProviderError as exc:
        logger.warning("Payout account for workspace %s failed: %s", workspace_id, exc)
        raise HTTPException(status_code=502, detail="This bank account couldn't be connected. Check it, or try again in a few minutes.") from exc
    _tell_managers(db, workspace, f"{user.full_name} set the bank account for online payments to {name}, {bank['name']}, ending {number[-4:]}.")
    logger.info("Payout account for workspace %s set by user %s (record %s)", workspace_id, user.id, account.id)
    return _out(db, workspace_id, membership)


@router.delete("", response_model=schemas.PayoutAccountOut)
def stop_online_payments(
    workspace_id: int, db: MongoStore = Depends(get_db), membership=Depends(require_workspace_permission(MANAGE))
):
    """Stop taking online payments. No password: stopping is the safe direction."""
    account = db.find_one("payout_accounts", {"workspace_id": workspace_id, "active": True})
    if account:
        db.update_one("payout_accounts", {"id": account.id}, {"active": False})
        user = db.find_by_id("users", membership.user_id)
        _tell_managers(db, db.find_by_id("workspaces", workspace_id), f"{user.full_name} turned off online payments.")
    return _out(db, workspace_id, membership)


def _tell_managers(db: MongoStore, workspace, what: str) -> None:
    """Email everyone who can change payouts, so a change nobody expected gets noticed."""
    role_ids = [role.id for role in db.find_many("roles", {"workspace_id": workspace.id, "permissions": MANAGE})]
    members = db.find_many("workspace_members", {"workspace_id": workspace.id, "status": "active", "role_id": {"$in": role_ids}})
    for user in db.find_by_ids("users", (member.user_id for member in members)).values():
        run_in_background(
            "payout-change-email",
            send_payout_change_email,
            to_email=user.email,
            workspace_name=workspace.name,
            workspace_slug=workspace.slug,
            what=what,
        )
