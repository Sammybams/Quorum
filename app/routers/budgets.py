from fastapi import APIRouter, Depends, HTTPException, Response

from .. import schemas
from ..database import DESC, MongoStore, get_db
from ..pagination import PageParams, page_params, paged
from ..rbac import require_workspace_permission
from ..utils.csv_safe import csv_text
from ..utils.urls import normalize_slug

router = APIRouter(prefix="/workspaces/{workspace_id}/budgets", tags=["budgets"])


def _budget_out(db: MongoStore, budget) -> schemas.BudgetOut:
    lines = db.find_many("budget_lines", {"budget_id": budget.id})
    planned_total = sum(float(line.get("planned_amount", 0)) for line in lines)
    actual_total = sum(float(line.get("actual_amount", 0)) for line in lines)
    return schemas.BudgetOut(
        id=budget.id,
        workspace_id=budget.workspace_id,
        name=budget.name,
        description=budget.get("description"),
        period_label=budget.get("period_label"),
        status=budget.get("status", "draft"),
        planned_total=planned_total,
        actual_total=actual_total,
        created_at=budget.created_at,
    )


def _line_out(line) -> schemas.BudgetLineOut:
    return schemas.BudgetLineOut(
        id=line.id,
        budget_id=line.budget_id,
        name=line.name,
        planned_amount=float(line.get("planned_amount", 0)),
        actual_amount=float(line.get("actual_amount", 0)),
        notes=line.get("notes"),
        created_at=line.created_at,
    )


def _budget_or_404(db: MongoStore, workspace_id: int, budget_id: int):
    budget = db.find_one("budgets", {"id": budget_id, "workspace_id": workspace_id})
    if not budget:
        raise HTTPException(status_code=404, detail="Budget not found")
    return budget


@router.get("", response_model=schemas.Page[schemas.BudgetOut])
def list_budgets(
    workspace_id: int,
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.view")),
):
    return paged(
        db, "budgets", {"workspace_id": workspace_id}, [("created_at", DESC)], page,
        out=lambda rows: [_budget_out(db, budget) for budget in rows],
    )


@router.post("", response_model=schemas.BudgetOut, status_code=201)
def create_budget(
    workspace_id: int,
    payload: schemas.BudgetCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    budget = db.insert("budgets", {"workspace_id": workspace_id, "status": "draft", **payload.model_dump()})
    return _budget_out(db, budget)


@router.get("/{budget_id}", response_model=schemas.BudgetDetailOut)
def get_budget(
    workspace_id: int,
    budget_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.view")),
):
    budget = _budget_or_404(db, workspace_id, budget_id)
    lines = db.find_many("budget_lines", {"budget_id": budget.id}, sort=[("created_at", DESC)])
    return schemas.BudgetDetailOut(**_budget_out(db, budget).model_dump(), lines=[_line_out(line) for line in lines])


@router.patch("/{budget_id}", response_model=schemas.BudgetOut)
def update_budget(
    workspace_id: int,
    budget_id: int,
    payload: schemas.BudgetUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    budget = _budget_or_404(db, workspace_id, budget_id)
    budget.update(payload.model_dump(exclude_unset=True))
    budget = db.save("budgets", budget)
    return _budget_out(db, budget)


@router.post("/{budget_id}/lines", response_model=schemas.BudgetLineOut, status_code=201)
def create_budget_line(
    workspace_id: int,
    budget_id: int,
    payload: schemas.BudgetLineCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    _budget_or_404(db, workspace_id, budget_id)
    line = db.insert(
        "budget_lines",
        {
            "budget_id": budget_id,
            "workspace_id": workspace_id,
            "name": payload.name.strip(),
            "planned_amount": payload.planned_amount,
            "actual_amount": 0,
            "notes": payload.notes,
        },
    )
    return _line_out(line)


@router.post("/{budget_id}/lines/{line_id}/expenditures", response_model=schemas.BudgetLineOut, status_code=201)
def log_expenditure(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    payload: schemas.ExpenditureCreate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    _budget_or_404(db, workspace_id, budget_id)
    # The budget is already checked to belong to this workspace, so match the line by budget.
    # (Older seeded lines were stored without workspace_id; backfill it when we see one.)
    line = db.find_one("budget_lines", {"id": line_id, "budget_id": budget_id})
    if not line:
        raise HTTPException(status_code=404, detail="Budget line not found")
    if line.get("workspace_id") != workspace_id:
        db.update_one("budget_lines", {"id": line.id}, {"workspace_id": workspace_id})
    db.insert(
        "expenditures",
        {
            "budget_line_id": line_id,
            "budget_id": budget_id,
            "workspace_id": workspace_id,
            "amount": payload.amount,
            "notes": payload.notes,
            "spent_at": payload.spent_at,
        },
    )
    # Atomic increment so two people logging spend at once don't overwrite each other.
    line = db.increment("budget_lines", {"id": line.id}, "actual_amount", payload.amount)
    return _line_out(line)


def _line_or_404(db: MongoStore, workspace_id: int, budget_id: int, line_id: int):
    _budget_or_404(db, workspace_id, budget_id)
    line = db.find_one("budget_lines", {"id": line_id, "budget_id": budget_id})
    if not line:
        raise HTTPException(status_code=404, detail="Budget line not found")
    return line


def _expenditure_out(item) -> schemas.ExpenditureOut:
    return schemas.ExpenditureOut(
        id=item.id,
        budget_line_id=item.budget_line_id,
        amount=float(item.get("amount", 0)),
        notes=item.get("notes"),
        spent_at=item.get("spent_at"),
        created_at=item.created_at,
    )


@router.delete("/{budget_id}", status_code=204)
def delete_budget(
    workspace_id: int,
    budget_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    budget = _budget_or_404(db, workspace_id, budget_id)
    line_ids = [line.id for line in db.find_many("budget_lines", {"budget_id": budget.id})]
    if line_ids:
        db.delete_many("expenditures", {"budget_line_id": {"$in": line_ids}})
    db.delete_many("budget_lines", {"budget_id": budget.id})
    db.delete_one("budgets", {"id": budget.id, "workspace_id": workspace_id})
    return Response(status_code=204)


@router.patch("/{budget_id}/lines/{line_id}", response_model=schemas.BudgetLineOut)
def update_budget_line(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    payload: schemas.BudgetLineUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    line = _line_or_404(db, workspace_id, budget_id, line_id)
    values = payload.model_dump(exclude_unset=True)
    if "name" in values and values["name"] is not None:
        values["name"] = values["name"].strip()
    values = {key: value for key, value in values.items() if value is not None or key == "notes"}
    if not values:
        return _line_out(line)
    return _line_out(db.update_one("budget_lines", {"id": line.id}, values))


@router.delete("/{budget_id}/lines/{line_id}", status_code=204)
def delete_budget_line(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    line = _line_or_404(db, workspace_id, budget_id, line_id)
    db.delete_many("expenditures", {"budget_line_id": line.id})
    db.delete_one("budget_lines", {"id": line.id})
    return Response(status_code=204)


@router.get("/{budget_id}/lines/{line_id}/expenditures", response_model=schemas.Page[schemas.ExpenditureOut])
def list_expenditures(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.view")),
):
    line = _line_or_404(db, workspace_id, budget_id, line_id)
    return paged(
        db, "expenditures", {"budget_line_id": line.id}, [("created_at", DESC)], page,
        out=lambda rows: [_expenditure_out(item) for item in rows],
    )


def _expenditure_or_404(db: MongoStore, line, expenditure_id: int):
    item = db.find_one("expenditures", {"id": expenditure_id, "budget_line_id": line.id})
    if not item:
        raise HTTPException(status_code=404, detail="Spend entry not found")
    return item


@router.patch("/{budget_id}/lines/{line_id}/expenditures/{expenditure_id}", response_model=schemas.BudgetLineOut)
def update_expenditure(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    expenditure_id: int,
    payload: schemas.ExpenditureUpdate,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    line = _line_or_404(db, workspace_id, budget_id, line_id)
    item = _expenditure_or_404(db, line, expenditure_id)
    values = payload.model_dump(exclude_unset=True)
    delta = 0.0
    if values.get("amount") is not None:
        delta = float(values["amount"]) - float(item.get("amount", 0))
    db.update_one("expenditures", {"id": item.id}, {k: v for k, v in values.items() if v is not None or k == "notes"})
    if delta:
        line = db.increment("budget_lines", {"id": line.id}, "actual_amount", delta)
    return _line_out(line)


@router.delete("/{budget_id}/lines/{line_id}/expenditures/{expenditure_id}", response_model=schemas.BudgetLineOut)
def delete_expenditure(
    workspace_id: int,
    budget_id: int,
    line_id: int,
    expenditure_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.manage")),
):
    line = _line_or_404(db, workspace_id, budget_id, line_id)
    item = _expenditure_or_404(db, line, expenditure_id)
    db.delete_one("expenditures", {"id": item.id})
    line = db.increment("budget_lines", {"id": line.id}, "actual_amount", -float(item.get("amount", 0)))
    return _line_out(line)


@router.get("/{budget_id}/export")
def export_budget(
    workspace_id: int,
    budget_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("budgets.view")),
):
    budget = _budget_or_404(db, workspace_id, budget_id)
    lines = db.find_many("budget_lines", {"budget_id": budget.id}, sort=[("created_at", DESC)])
    rows = ["name,planned_amount,actual_amount,notes"]
    for line in lines:
        safe_name = csv_text(line.name).replace('"', '""')
        safe_notes = csv_text(line.get("notes")).replace('"', '""')
        rows.append(
            ",".join(
                [
                    f'"{safe_name}"',
                    str(float(line.get("planned_amount", 0))),
                    str(float(line.get("actual_amount", 0))),
                    f'"{safe_notes}"',
                ]
            )
        )
    return Response(
        "\n".join(rows),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{normalize_slug(budget.name) or budget.id}-budget.csv"'},
    )
