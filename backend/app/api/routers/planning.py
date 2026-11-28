from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user, require_trusted_origin
from app.db.session import get_db
from app.models import (
    Budget,
    RecurringBill,
    SavingsContribution,
    SavingsGoal,
    Transaction,
    User,
    UserCategory,
)
from app.schemas.planning import (
    BudgetCreate,
    BudgetResponse,
    BudgetUpdate,
    RecurringBillCreate,
    RecurringBillResponse,
    RecurringBillUpdate,
    RecurringCandidate,
    SavingsContributionCreate,
    SavingsContributionResponse,
    SavingsGoalCreate,
    SavingsGoalResponse,
    SavingsGoalUpdate,
)
from app.services.finance import estimate_goal_completion
from app.services.planning import advance_due_date, detect_recurring_transactions

router = APIRouter(tags=["financial planning"])
protected_mutation = [Depends(require_trusted_origin)]
ZERO = Decimal("0.00")


def _not_found(resource: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{resource} not found.",
    )


def _month_bounds(today: date) -> tuple[date, date]:
    start = today.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1)
    else:
        end = date(start.year, start.month + 1, 1)
    return start, end


def _owned_category(
    db: Session,
    *,
    user_id: UUID,
    category_id: UUID | None,
    category_type: str,
) -> UserCategory | None:
    if category_id is None:
        return None
    category = db.scalar(
        select(UserCategory).where(
            UserCategory.id == category_id,
            UserCategory.user_id == user_id,
        )
    )
    if category is None:
        raise _not_found("Category")
    if category.category_type not in (category_type, "both"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Category must be a {category_type} category.",
        )
    return category


def _budget_response(
    db: Session,
    *,
    budget: Budget,
    category: UserCategory,
    user_id: UUID,
) -> BudgetResponse:
    spent = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.user_id == user_id,
            Transaction.category_id == category.id,
            Transaction.currency == budget.currency,
            Transaction.direction == "expense",
            Transaction.occurred_at
            >= datetime.combine(budget.period_start, time.min, timezone.utc),
            Transaction.occurred_at
            < datetime.combine(budget.period_end, time.min, timezone.utc),
        )
    )
    spent_amount = Decimal(spent or ZERO)
    percentage = (
        (spent_amount / budget.amount * Decimal(100)).quantize(Decimal("0.01"))
        if budget.amount > ZERO
        else ZERO
    )
    warning = (
        "exceeded"
        if percentage >= 100
        else "approaching"
        if percentage >= 80
        else "normal"
    )
    return BudgetResponse(
        id=budget.id,
        category_id=category.id,
        category_name=category.name,
        amount=budget.amount,
        currency=budget.currency,
        spent=spent_amount,
        remaining=budget.amount - spent_amount,
        percentage_used=percentage,
        warning_level=warning,
        period_start=budget.period_start,
        period_end=budget.period_end,
    )


def _owned_budget(
    db: Session, *, user_id: UUID, budget_id: UUID
) -> tuple[Budget, UserCategory]:
    result = db.execute(
        select(Budget, UserCategory)
        .join(UserCategory, UserCategory.id == Budget.category_id)
        .where(Budget.id == budget_id, Budget.user_id == user_id)
    ).first()
    if result is None:
        raise _not_found("Budget")
    return result


@router.get("/api/budgets", response_model=list[BudgetResponse])
def list_budgets(
    currency: str | None = Query(default=None, pattern=r"^[A-Z]{3}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BudgetResponse]:
    month_start, _ = _month_bounds(datetime.now(timezone.utc).date())
    statement = (
        select(Budget, UserCategory)
        .join(UserCategory, UserCategory.id == Budget.category_id)
        .where(
            Budget.user_id == current_user.id,
            Budget.period_start == month_start,
        )
        .order_by(UserCategory.name)
    )
    if currency:
        statement = statement.where(Budget.currency == currency)
    return [
        _budget_response(
            db, budget=budget, category=category, user_id=current_user.id
        )
        for budget, category in db.execute(statement)
    ]


@router.post(
    "/api/budgets",
    response_model=BudgetResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_budget(
    payload: BudgetCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BudgetResponse:
    category = _owned_category(
        db,
        user_id=current_user.id,
        category_id=payload.category_id,
        category_type="expense",
    )
    if category is None:
        raise _not_found("Category")
    start, end = _month_bounds(datetime.now(timezone.utc).date())
    existing = db.scalar(
        select(Budget.id).where(
            Budget.user_id == current_user.id,
            Budget.category_id == category.id,
            Budget.period_start == start,
            Budget.currency == payload.currency,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget already exists for this category and month.",
        )
    budget = Budget(
        user_id=current_user.id,
        category_id=category.id,
        name=category.name,
        amount=payload.amount,
        currency=payload.currency,
        period_start=start,
        period_end=end,
    )
    db.add(budget)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget already exists for this category and month.",
        ) from None
    db.refresh(budget)
    return _budget_response(
        db, budget=budget, category=category, user_id=current_user.id
    )


@router.patch(
    "/api/budgets/{budget_id}",
    response_model=BudgetResponse,
    dependencies=protected_mutation,
)
def update_budget(
    budget_id: UUID,
    payload: BudgetUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BudgetResponse:
    budget, category = _owned_budget(
        db, user_id=current_user.id, budget_id=budget_id
    )
    changes = payload.model_dump(exclude_unset=True)
    next_category = category
    if "category_id" in changes:
        next_category = _owned_category(
            db,
            user_id=current_user.id,
            category_id=changes["category_id"],
            category_type="expense",
        )
        if next_category is None:
            raise _not_found("Category")
        existing = db.scalar(
            select(Budget.id).where(
                Budget.user_id == current_user.id,
                Budget.category_id == next_category.id,
                Budget.period_start == budget.period_start,
                Budget.currency == budget.currency,
                Budget.id != budget.id,
            )
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A budget already exists for this category and month.",
            )
        budget.category_id = next_category.id
        budget.name = next_category.name
    if "amount" in changes:
        budget.amount = changes["amount"]
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget already exists for this category and month.",
        ) from None
    db.refresh(budget)
    return _budget_response(
        db, budget=budget, category=next_category, user_id=current_user.id
    )


@router.delete(
    "/api/budgets/{budget_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_budget(
    budget_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    budget, _ = _owned_budget(db, user_id=current_user.id, budget_id=budget_id)
    db.delete(budget)
    db.commit()


def _bill_response(bill: RecurringBill) -> RecurringBillResponse:
    category = bill.category
    return RecurringBillResponse(
        id=bill.id,
        category_id=category.id if category else None,
        category_name=category.name if category else None,
        name=bill.name,
        amount=bill.amount,
        currency=bill.currency,
        frequency=bill.frequency,
        due_date=bill.due_date,
        last_paid_at=bill.last_paid_at,
        is_active=bill.is_active,
    )


def _owned_bill(
    db: Session, *, user_id: UUID, bill_id: UUID
) -> RecurringBill:
    bill = db.scalar(
        select(RecurringBill)
        .options(joinedload(RecurringBill.category))
        .where(RecurringBill.id == bill_id, RecurringBill.user_id == user_id)
    )
    if bill is None:
        raise _not_found("Recurring bill")
    return bill


@router.get(
    "/api/recurring-bills/detected",
    response_model=list[RecurringCandidate],
)
def list_detected_recurring(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecurringCandidate]:
    return detect_recurring_transactions(db, user_id=current_user.id)


@router.get(
    "/api/recurring-bills",
    response_model=list[RecurringBillResponse],
)
def list_recurring_bills(
    currency: str | None = Query(default=None, pattern=r"^[A-Z]{3}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecurringBillResponse]:
    statement = (
        select(RecurringBill)
        .options(joinedload(RecurringBill.category))
        .where(RecurringBill.user_id == current_user.id)
        .order_by(RecurringBill.is_active.desc(), RecurringBill.due_date.asc())
    )
    if currency:
        statement = statement.where(RecurringBill.currency == currency)
    return [_bill_response(bill) for bill in db.scalars(statement)]


@router.post(
    "/api/recurring-bills",
    response_model=RecurringBillResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_recurring_bill(
    payload: RecurringBillCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringBillResponse:
    category = _owned_category(
        db,
        user_id=current_user.id,
        category_id=payload.category_id,
        category_type="expense",
    )
    bill = RecurringBill(
        user_id=current_user.id,
        category_id=category.id if category else None,
        name=payload.name,
        amount=payload.amount,
        currency=payload.currency,
        frequency=payload.frequency,
        due_date=payload.due_date,
        is_active=True,
    )
    db.add(bill)
    db.commit()
    return _bill_response(_owned_bill(db, user_id=current_user.id, bill_id=bill.id))


@router.patch(
    "/api/recurring-bills/{bill_id}",
    response_model=RecurringBillResponse,
    dependencies=protected_mutation,
)
def update_recurring_bill(
    bill_id: UUID,
    payload: RecurringBillUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringBillResponse:
    bill = _owned_bill(db, user_id=current_user.id, bill_id=bill_id)
    changes = payload.model_dump(exclude_unset=True)
    if "category_id" in changes:
        category = _owned_category(
            db,
            user_id=current_user.id,
            category_id=changes["category_id"],
            category_type="expense",
        )
        bill.category_id = category.id if category else None
    for field in ("name", "amount", "frequency", "due_date", "is_active"):
        if field in changes:
            setattr(bill, field, changes[field])
    db.commit()
    return _bill_response(_owned_bill(db, user_id=current_user.id, bill_id=bill.id))


@router.post(
    "/api/recurring-bills/{bill_id}/paid",
    response_model=RecurringBillResponse,
    dependencies=protected_mutation,
)
def mark_recurring_bill_paid(
    bill_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringBillResponse:
    bill = _owned_bill(db, user_id=current_user.id, bill_id=bill_id)
    if not bill.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An inactive recurring bill cannot be marked paid.",
        )
    today = datetime.now(timezone.utc).date()
    bill.last_paid_at = datetime.now(timezone.utc)
    bill.due_date = advance_due_date(bill.due_date, bill.frequency, today)
    db.commit()
    return _bill_response(_owned_bill(db, user_id=current_user.id, bill_id=bill.id))


@router.delete(
    "/api/recurring-bills/{bill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_recurring_bill(
    bill_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    bill = _owned_bill(db, user_id=current_user.id, bill_id=bill_id)
    db.delete(bill)
    db.commit()


def _goal_response(
    db: Session, *, goal: SavingsGoal, user_id: UUID
) -> SavingsGoalResponse:
    saved = db.scalar(
        select(func.coalesce(func.sum(SavingsContribution.amount), 0)).where(
            SavingsContribution.user_id == user_id,
            SavingsContribution.goal_id == goal.id,
        )
    )
    contribution_count = db.scalar(
        select(func.count()).where(
            SavingsContribution.user_id == user_id,
            SavingsContribution.goal_id == goal.id,
        )
    ) or 0
    current_amount = Decimal(saved or ZERO)
    percentage = min(
        Decimal("100"),
        current_amount / goal.target_amount * Decimal("100"),
    ).quantize(Decimal("0.01"))
    return SavingsGoalResponse(
        id=goal.id,
        name=goal.name,
        target_amount=goal.target_amount,
        current_amount=current_amount,
        currency=goal.currency,
        target_date=goal.target_date,
        estimated_completion_date=estimate_goal_completion(
            db, user_id=user_id, goal=goal, saved=current_amount
        ),
        progress_percentage=percentage,
        contribution_count=contribution_count,
        created_at=goal.created_at,
    )


def _owned_goal(
    db: Session, *, user_id: UUID, goal_id: UUID
) -> SavingsGoal:
    goal = db.scalar(
        select(SavingsGoal).where(
            SavingsGoal.id == goal_id,
            SavingsGoal.user_id == user_id,
        )
    )
    if goal is None:
        raise _not_found("Savings goal")
    return goal


@router.get(
    "/api/savings-goals",
    response_model=list[SavingsGoalResponse],
)
def list_savings_goals(
    currency: str | None = Query(default=None, pattern=r"^[A-Z]{3}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavingsGoalResponse]:
    statement = (
        select(SavingsGoal)
        .where(SavingsGoal.user_id == current_user.id)
        .order_by(SavingsGoal.created_at.desc())
    )
    if currency:
        statement = statement.where(SavingsGoal.currency == currency)
    return [
        _goal_response(db, goal=goal, user_id=current_user.id)
        for goal in db.scalars(statement)
    ]


@router.post(
    "/api/savings-goals",
    response_model=SavingsGoalResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_savings_goal(
    payload: SavingsGoalCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavingsGoalResponse:
    goal = SavingsGoal(
        user_id=current_user.id,
        name=payload.name,
        target_amount=payload.target_amount,
        currency=payload.currency,
        target_date=payload.target_date,
    )
    db.add(goal)
    db.flush()
    if payload.current_amount > ZERO:
        db.add(
            SavingsContribution(
                user_id=current_user.id,
                goal_id=goal.id,
                amount=payload.current_amount,
                note="Starting balance",
            )
        )
    db.commit()
    db.refresh(goal)
    return _goal_response(db, goal=goal, user_id=current_user.id)


@router.patch(
    "/api/savings-goals/{goal_id}",
    response_model=SavingsGoalResponse,
    dependencies=protected_mutation,
)
def update_savings_goal(
    goal_id: UUID,
    payload: SavingsGoalUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavingsGoalResponse:
    goal = _owned_goal(db, user_id=current_user.id, goal_id=goal_id)
    changes = payload.model_dump(exclude_unset=True)
    if "target_amount" in changes:
        current_amount = db.scalar(
            select(func.coalesce(func.sum(SavingsContribution.amount), 0)).where(
                SavingsContribution.user_id == current_user.id,
                SavingsContribution.goal_id == goal.id,
            )
        )
        if changes["target_amount"] < Decimal(current_amount or ZERO):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Target amount cannot be lower than current contributions.",
            )
    for field, value in changes.items():
        setattr(goal, field, value)
    db.commit()
    db.refresh(goal)
    return _goal_response(db, goal=goal, user_id=current_user.id)


@router.post(
    "/api/savings-goals/{goal_id}/contributions",
    response_model=SavingsGoalResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def add_savings_contribution(
    goal_id: UUID,
    payload: SavingsContributionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavingsGoalResponse:
    goal = _owned_goal(db, user_id=current_user.id, goal_id=goal_id)
    db.add(
        SavingsContribution(
            user_id=current_user.id,
            goal_id=goal.id,
            amount=payload.amount,
            note=payload.note.strip() if payload.note else None,
        )
    )
    db.commit()
    db.refresh(goal)
    return _goal_response(db, goal=goal, user_id=current_user.id)


@router.get(
    "/api/savings-goals/{goal_id}/contributions",
    response_model=list[SavingsContributionResponse],
)
def list_savings_contributions(
    goal_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavingsContributionResponse]:
    _owned_goal(db, user_id=current_user.id, goal_id=goal_id)
    contributions = db.scalars(
        select(SavingsContribution)
        .where(
            SavingsContribution.user_id == current_user.id,
            SavingsContribution.goal_id == goal_id,
        )
        .order_by(SavingsContribution.contributed_at.desc())
    )
    return [
        SavingsContributionResponse(
            id=item.id,
            amount=item.amount,
            note=item.note,
            contributed_at=item.contributed_at,
        )
        for item in contributions
    ]


@router.delete(
    "/api/savings-goals/{goal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_savings_goal(
    goal_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    goal = _owned_goal(db, user_id=current_user.id, goal_id=goal_id)
    db.delete(goal)
    db.commit()
