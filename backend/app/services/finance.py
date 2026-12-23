import hashlib
import json
import unicodedata
from collections import defaultdict
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.db.expressions import money_sum
from app.models import (
    Budget,
    FinancialAccount,
    RecurringBill,
    SavingsContribution,
    SavingsGoal,
    Transaction,
    UserCategory,
)
from app.schemas.finance import (
    BillSummary,
    BudgetSummary,
    AccountResponse,
    CashFlowMonth,
    DashboardSummary,
    ExpenseCategoryTotal,
    GoalSummary,
    TransactionResponse,
)

ZERO = Decimal("0.00")
CATEGORY_COLORS = (
    "#16845b",
    "#6e9d82",
    "#e5a56a",
    "#dd796d",
    "#546579",
    "#cbd2c8",
)


def _normalize_fingerprint_text(value: str | None) -> str:
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(normalized.split())


def transaction_fingerprint(
    *,
    account_id: UUID,
    occurred_at: datetime,
    amount: Decimal,
    direction: str,
    description: str,
    merchant: str | None,
) -> str:
    timestamp = occurred_at
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    else:
        timestamp = timestamp.astimezone(timezone.utc)
    payload = {
        "account_id": str(account_id),
        "amount": format(amount.quantize(Decimal("0.01")), "f"),
        "date": timestamp.isoformat(timespec="seconds"),
        "description": _normalize_fingerprint_text(description),
        "direction": direction,
        "merchant": _normalize_fingerprint_text(merchant),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def transaction_response(transaction: Transaction) -> TransactionResponse:
    account = transaction.financial_account
    if account is None:
        raise ValueError("A persisted transaction must have an account")
    category = transaction.category
    return TransactionResponse(
        id=transaction.id,
        account_id=account.id,
        account_name=account.display_name,
        category_id=category.id if category else None,
        category_name=category.name if category else None,
        amount=transaction.amount,
        currency=transaction.currency,
        direction=transaction.direction,
        description=transaction.description,
        merchant=transaction.merchant,
        notes=transaction.notes,
        source=transaction.source,
        is_recurring=transaction.is_recurring,
        categorization_source=transaction.categorization_source,
        categorization_confidence=transaction.categorization_confidence,
        categorization_reason=transaction.categorization_reason,
        needs_review=transaction.needs_review,
        counterparty_key=transaction.counterparty_key,
        occurred_at=ensure_utc(transaction.occurred_at),
        created_at=ensure_utc(transaction.created_at),
    )


def get_transaction(
    db: Session, *, user_id: UUID, transaction_id: UUID
) -> Transaction | None:
    return db.scalar(
        select(Transaction)
        .options(
            joinedload(Transaction.financial_account),
            joinedload(Transaction.category),
        )
        .where(Transaction.id == transaction_id, Transaction.user_id == user_id)
    )


def account_transaction_totals(
    db: Session, *, user_id: UUID
) -> dict[UUID, dict[str, Decimal]]:
    rows = db.execute(
        select(
            Transaction.financial_account_id,
            Transaction.direction,
            func.sum(Transaction.amount),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.financial_account_id.is_not(None),
        )
        .group_by(Transaction.financial_account_id, Transaction.direction)
    )
    totals: dict[UUID, dict[str, Decimal]] = defaultdict(
        lambda: {"income": ZERO, "expense": ZERO}
    )
    for account_id, direction, amount in rows:
        if account_id is not None:
            totals[account_id][direction] = Decimal(amount or ZERO)
    return totals


def current_account_balance(
    account: FinancialAccount, transaction_totals: dict[str, Decimal]
) -> Decimal:
    income = transaction_totals.get("income", ZERO)
    expenses = transaction_totals.get("expense", ZERO)
    movement = expenses - income if account.account_type == "credit_card" else income - expenses
    return (account.opening_balance + movement).quantize(Decimal("0.01"))


def account_response(
    account: FinancialAccount, transaction_totals: dict[str, Decimal]
) -> AccountResponse:
    return AccountResponse(
        id=account.id,
        display_name=account.display_name,
        institution_name=account.institution_name,
        account_type=account.account_type,
        currency=account.currency,
        opening_balance=account.opening_balance,
        current_balance=current_account_balance(account, transaction_totals),
        is_active=account.is_active,
        created_at=ensure_utc(account.created_at),
    )


def _next_month(month_start: date) -> date:
    return date(month_start.year + (month_start.month == 12), month_start.month % 12 + 1, 1)


def _monthly_recurring_amount(bill: RecurringBill) -> Decimal:
    multipliers = {
        "weekly": Decimal(52) / Decimal(12),
        "monthly": Decimal(1),
        "quarterly": Decimal(1) / Decimal(3),
        "yearly": Decimal(1) / Decimal(12),
    }
    return bill.amount * multipliers[bill.frequency]


def estimate_goal_completion(
    db: Session, *, user_id: UUID, goal: SavingsGoal, saved: Decimal
) -> date | None:
    if saved >= goal.target_amount:
        return None
    contributions = list(
        db.scalars(
            select(SavingsContribution)
            .where(
                SavingsContribution.user_id == user_id,
                SavingsContribution.goal_id == goal.id,
            )
            .order_by(SavingsContribution.contributed_at.asc())
        )
    )
    if len(contributions) < 2:
        return None
    first_date = ensure_utc(contributions[0].contributed_at).date()
    today = datetime.now(timezone.utc).date()
    elapsed_days = (today - first_date).days
    if elapsed_days < 7 or saved <= ZERO:
        return None
    daily_rate = saved / Decimal(elapsed_days)
    remaining_days = int(
        ((goal.target_amount - saved) / daily_rate).to_integral_value(rounding="ROUND_CEILING")
    )
    return today + timedelta(days=remaining_days)


def dashboard_summary(
    db: Session,
    *,
    user_id: UUID,
    currency: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> DashboardSummary:
    now = datetime.now(timezone.utc)
    today = now.date()
    current_month_start = today.replace(day=1)
    start_date = date_from or current_month_start
    end_date = date_to or today
    start_at = datetime.combine(start_date, datetime.min.time(), timezone.utc)
    end_at = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), timezone.utc)
    month_offset = start_date.year * 12 + start_date.month - 1
    end_month_offset = end_date.year * 12 + end_date.month - 1

    accounts = list(
        db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.is_active.is_(True),
            )
        )
    )
    transaction_totals = account_transaction_totals(db, user_id=user_id)
    available_currencies = {account.currency for account in accounts}
    available_currencies.update(
        db.scalars(
            select(Transaction.currency)
            .where(Transaction.user_id == user_id)
            .distinct()
        )
    )
    currencies = sorted(available_currencies)
    selected_currency = currency or (
        "INR" if "INR" in currencies else currencies[0] if currencies else "INR"
    )

    balance = ZERO
    for account in accounts:
        if account.currency != selected_currency:
            continue
        account_balance = current_account_balance(
            account, transaction_totals.get(account.id, {})
        )
        balance += -account_balance if account.account_type == "credit_card" else account_balance

    transactions = list(
        db.scalars(
            select(Transaction)
            .options(
                joinedload(Transaction.financial_account),
                joinedload(Transaction.category),
            )
            .where(
                Transaction.user_id == user_id,
                Transaction.currency == selected_currency,
                Transaction.occurred_at >= start_at,
                Transaction.occurred_at < end_at,
            )
            .order_by(Transaction.occurred_at.asc())
        )
    )
    cash_totals: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"income": ZERO, "expense": ZERO}
    )
    income_total = ZERO
    expense_total = ZERO
    category_totals: dict[str, tuple[Decimal, str | None]] = {}
    for transaction in transactions:
        occurred_at = ensure_utc(transaction.occurred_at)
        month_key = occurred_at.strftime("%Y-%m")
        cash_totals[month_key][transaction.direction] += transaction.amount
        if transaction.direction == "income":
            income_total += transaction.amount
        else:
            expense_total += transaction.amount
            category = transaction.category
            category_name = category.name if category else "Other"
            category_color = category.color if category else None
            previous_amount, previous_color = category_totals.get(
                category_name, (ZERO, category_color)
            )
            category_totals[category_name] = (
                previous_amount + transaction.amount,
                previous_color or category_color,
            )

    cash_flow: list[CashFlowMonth] = []
    for month_number in range(month_offset, end_month_offset + 1):
        year, zero_based_month = divmod(month_number, 12)
        key = f"{year:04d}-{zero_based_month + 1:02d}"
        values = cash_totals[key]
        cash_flow.append(
            CashFlowMonth(
                month=datetime(year, zero_based_month + 1, 1).strftime("%b"),
                income=values["income"],
                expenses=values["expense"],
            )
        )

    expense_categories = [
        ExpenseCategoryTotal(
            name=name,
            amount=amount,
            color=color or CATEGORY_COLORS[index % len(CATEGORY_COLORS)],
        )
        for index, (name, (amount, color)) in enumerate(
            sorted(category_totals.items(), key=lambda item: item[1][0], reverse=True)
        )
    ]
    recent_transactions = list(
        db.scalars(
            select(Transaction)
            .options(
                joinedload(Transaction.financial_account),
                joinedload(Transaction.category),
            )
            .where(
                Transaction.user_id == user_id,
                Transaction.currency == selected_currency,
                Transaction.occurred_at >= start_at,
                Transaction.occurred_at < end_at,
            )
            .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
            .limit(5)
        )
    )
    budget_rows = db.execute(
        select(Budget, UserCategory.name, UserCategory.color)
        .join(UserCategory, UserCategory.id == Budget.category_id)
        .where(
            Budget.user_id == user_id,
            Budget.currency == selected_currency,
            Budget.period_start == current_month_start,
        )
    )
    budget_progress: list[BudgetSummary] = []
    month_end = _next_month(current_month_start)
    for budget, category_name, category_color in budget_rows:
        spent = db.scalar(
            select(money_sum(Transaction.amount)).where(
                Transaction.user_id == user_id,
                Transaction.category_id == budget.category_id,
                Transaction.currency == selected_currency,
                Transaction.direction == "expense",
                Transaction.occurred_at >= datetime.combine(
                    current_month_start, datetime.min.time(), timezone.utc
                ),
                Transaction.occurred_at < datetime.combine(
                    month_end, datetime.min.time(), timezone.utc
                ),
            )
        )
        spent_amount = Decimal(spent or ZERO)
        percentage = (
            spent_amount / budget.amount * Decimal(100)
            if budget.amount > ZERO
            else ZERO
        )
        warning = "exceeded" if percentage >= 100 else "approaching" if percentage >= 80 else "normal"
        budget_progress.append(
            BudgetSummary(
                category=category_name,
                spent=spent_amount,
                limit=budget.amount,
                color=category_color or "#16845b",
                percentage_used=percentage.quantize(Decimal("0.01")),
                warning_level=warning,
            )
        )

    upcoming_records = list(
        db.scalars(
            select(RecurringBill)
            .where(
                RecurringBill.user_id == user_id,
                RecurringBill.currency == selected_currency,
                RecurringBill.is_active.is_(True),
                RecurringBill.due_date >= today,
                RecurringBill.due_date <= today + timedelta(days=30),
            )
            .order_by(RecurringBill.due_date.asc())
            .limit(5)
        )
    )
    upcoming_bills = [
        BillSummary(
            name=bill.name,
            amount=bill.amount,
            currency=bill.currency,
            frequency=bill.frequency,
            due_date=bill.due_date,
        )
        for bill in upcoming_records
    ]
    active_bills = list(
        db.scalars(
            select(RecurringBill).where(
                RecurringBill.user_id == user_id,
                RecurringBill.currency == selected_currency,
                RecurringBill.is_active.is_(True),
            )
        )
    )
    monthly_recurring_total = sum(
        (_monthly_recurring_amount(bill) for bill in active_bills), ZERO
    )
    goal_rows = list(
        db.scalars(
            select(SavingsGoal).where(
                SavingsGoal.user_id == user_id,
                SavingsGoal.currency == selected_currency,
            )
        )
    )
    savings_goals: list[GoalSummary] = []
    for goal in goal_rows:
        saved = db.scalar(
            select(money_sum(SavingsContribution.amount)).where(
                SavingsContribution.user_id == user_id,
                SavingsContribution.goal_id == goal.id,
            )
        )
        saved_amount = Decimal(saved or ZERO)
        savings_goals.append(
            GoalSummary(
                name=goal.name,
                target_amount=goal.target_amount,
                current_amount=saved_amount,
                currency=goal.currency,
                target_date=goal.target_date,
                estimated_completion_date=estimate_goal_completion(
                    db, user_id=user_id, goal=goal, saved=saved_amount
                ),
            )
        )

    has_demo = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.user_id == user_id,
            Transaction.source.in_(("demo", "demo_seed", "setu_sandbox")),
        )
    ) or 0
    has_non_demo = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.user_id == user_id,
            Transaction.source.not_in(("demo", "demo_seed", "setu_sandbox")),
        )
    ) or 0
    savings_rate = (
        ((income_total - expense_total) / income_total * Decimal("100")).quantize(
            Decimal("0.01")
        )
        if income_total > 0
        else ZERO
    )
    return DashboardSummary(
        currency=selected_currency,
        currencies=currencies,
        month_label=now.strftime("%B %Y"),
        period_label=(
            f"{start_date.strftime('%b %d, %Y')} – {end_date.strftime('%b %d, %Y')}"
        ),
        total_balance=balance.quantize(Decimal("0.01")),
        monthly_income=income_total.quantize(Decimal("0.01")),
        monthly_expenses=expense_total.quantize(Decimal("0.01")),
        savings_rate=savings_rate,
        cash_flow=cash_flow,
        expense_categories=expense_categories,
        recent_transactions=[transaction_response(tx) for tx in recent_transactions],
        budget_progress=budget_progress,
        upcoming_bills=upcoming_bills,
        savings_goals=savings_goals,
        monthly_recurring_total=monthly_recurring_total.quantize(Decimal("0.01")),
        demo_mode=bool(has_demo and not has_non_demo),
    )
