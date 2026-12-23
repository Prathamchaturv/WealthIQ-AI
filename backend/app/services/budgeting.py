"""Suggested monthly budget limits that follow income, upcoming bills and goal saving.

Every suggestion carries the reasons it differs from the user's typical month and from
the current limit, so the user can see why a limit changed. Limits the user set by hand
("manual") are never changed unless the user applies a suggestion to that category.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from statistics import median
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Budget, UserCategory
from app.services.planning import advance_due_date
from app.services.twin.history import TwinHistory, load_history, to_minor
from app.services.twin.report import data_status, money_text

# Essentials are trimmed by at most this share before anything else is cut further.
ESSENTIAL_CATEGORIES = frozenset(
    {"Groceries", "Healthcare", "Utilities", "Transportation", "Housing", "Education"}
)
NOT_BUDGETED = frozenset({"Transfers", "Investments", "Uncategorized"})
ESSENTIAL_MAX_CUT = 0.10
FLEXIBLE_MAX_CUT = 0.60
LOOKBACK_MONTHS = 3
MIN_HISTORY_DAYS = 28


@dataclass
class CommittedItem:
    name: str
    kind: str  # bill | regular_payment | goal
    amount: int
    due_date: date | None


@dataclass
class CategorySuggestion:
    category_id: UUID
    category_name: str
    kind: str  # essential | flexible
    typical: int
    last_month: int | None
    suggested: int
    current_limit: int | None
    current_source: str | None
    current_reason: str | None
    measure: str = "median"
    reasons: list[str] = field(default_factory=list)

    @property
    def manual_override(self) -> bool:
        return self.current_source == "manual" and self.current_limit is not None


@dataclass
class BudgetPlan:
    currency: str
    month_start: date
    history: TwinHistory
    available: bool
    message: str | None
    basis: str
    expected_income: int = 0
    income_note: str = ""
    committed: list[CommittedItem] = field(default_factory=list)
    room: int = 0
    typical_total: int = 0
    suggested_total: int = 0
    shortfall: int = 0
    summary: str = ""
    items: list[CategorySuggestion] = field(default_factory=list)

    @property
    def committed_total(self) -> int:
        return sum(item.amount for item in self.committed)


def month_bounds(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end


def _round_limit(value: int) -> int:
    """Round a limit (minor units) up to a tidy figure: 10 whole units, or 1 below 100 units."""
    step = 10 * 100 if value >= 100 * 100 else 100
    return -(-value // step) * step


def _shift_month(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _monthly_windows(history: TwinHistory) -> tuple[list[tuple[int, int]], str, bool]:
    """Index ranges into the daily history arrays, newest first: one per full past month.

    Returns the windows, a description of them, and whether they are full calendar months.
    """
    assert history.first_date is not None
    month_start = history.today.replace(day=1)
    windows: list[tuple[int, int]] = []
    for back in range(1, LOOKBACK_MONTHS + 1):
        start = _shift_month(month_start, -back)
        end = _shift_month(month_start, -back + 1)
        if start < history.first_date:
            break
        windows.append(((start - history.first_date).days, (end - history.first_date).days))
    if windows:
        count = len(windows)
        return windows, f"your last {count} full month{'s' if count > 1 else ''}", True
    # Less than one full calendar month: use the last 30 days as one month.
    end_index = history.history_days
    return [(max(0, end_index - 30), end_index)], f"your last {min(30, history.history_days)} days", False


def _committed_this_month(history: TwinHistory, month_start: date, month_end: date) -> list[CommittedItem]:
    items: list[CommittedItem] = []
    for bill in history.bills:
        due = bill.due_date
        if due < month_start:
            # Still unpaid from an earlier month, so it has to be paid now.
            items.append(CommittedItem(f"{bill.name} (overdue)", "bill", bill.amount, due))
        while due < month_end:
            if due >= month_start:
                items.append(CommittedItem(bill.name, "bill", bill.amount, due))
            due = advance_due_date(due, bill.frequency, due)
    for stream in history.expense_streams:
        day = min(stream.day_of_month, monthrange(month_start.year, month_start.month)[1])
        items.append(
            CommittedItem(
                f"{stream.name} (regular payment)",
                "regular_payment",
                int(median(stream.amounts)),
                month_start.replace(day=day),
            )
        )
    for goal in history.goals:
        if goal.monthly > 0:
            items.append(CommittedItem(f"{goal.name} (goal saving)", "goal", goal.monthly, None))
    return items


def _distribute_cut(items: list[CategorySuggestion], cut: int) -> int:
    """Cut flexible categories first (up to 60%), then essentials (up to 10%). Returns what is left uncut."""
    for kind, max_cut in (("flexible", FLEXIBLE_MAX_CUT), ("essential", ESSENTIAL_MAX_CUT)):
        group = [item for item in items if item.kind == kind]
        capacity = sum(int(item.typical * max_cut) for item in group)
        if cut <= 0 or capacity <= 0:
            continue
        share = min(1.0, cut / capacity)
        for item in group:
            reduction = int(item.typical * max_cut * share)
            item.suggested = item.typical - reduction
        cut -= min(cut, capacity)
    return max(0, cut)


def build_budget_plan(
    db: Session, *, user_id: UUID, currency: str, today: date | None = None
) -> BudgetPlan:
    today = today or datetime.now(timezone.utc).date()
    month_start, month_end = month_bounds(today)
    history = load_history(db, user_id=user_id, currency=currency, today=today)
    status = data_status(history)
    plan = BudgetPlan(
        currency=currency,
        month_start=month_start,
        history=history,
        available=False,
        message=None,
        basis="",
    )
    if history.first_date is None or history.history_days < MIN_HISTORY_DAYS:
        plan.message = (
            f"Suggested limits need at least {MIN_HISTORY_DAYS} days of {currency} transactions. "
            "Add or import more history, or set limits by hand."
        )
        return plan

    windows, plan.basis, full_months = _monthly_windows(history)
    categories = {
        category.name: category
        for category in db.scalars(select(UserCategory).where(UserCategory.user_id == user_id))
    }
    budgets = {
        budget.category_id: budget
        for budget in db.scalars(
            select(Budget).where(
                Budget.user_id == user_id,
                Budget.currency == currency,
                Budget.period_start == month_start,
            )
        )
    }

    # Income: regular streams at their usual amount, plus the median month of irregular income.
    stream_income = sum(int(median(stream.amounts)) for stream in history.streams)
    irregular = [int(history.irregular_income_daily[a:b].sum()) for a, b in windows]
    irregular_typical = int(median(irregular)) if irregular else 0
    plan.expected_income = stream_income + irregular_typical
    parts = []
    if history.streams:
        names = ", ".join(stream.name for stream in history.streams[:3])
        parts.append(f"regular income from {names} ({money_text(currency, stream_income)})")
    if irregular_typical:
        parts.append(f"a typical month of irregular income ({money_text(currency, irregular_typical)})")
    plan.income_note = (
        "Expected income is " + " plus ".join(parts) + "."
        if parts
        else "No income was found in this period, so limits are based on spending only."
    )

    plan.committed = _committed_this_month(history, month_start, month_end)
    plan.room = plan.expected_income - plan.committed_total

    for name, daily in history.spend_by_category.items():
        category = categories.get(name)
        if name in NOT_BUDGETED or category is None or category.category_type == "income":
            continue
        monthly = [int(daily[a:b].sum()) for a, b in windows]
        typical = int(median(monthly))
        measure = "median"
        if typical <= 0 and any(monthly):
            # Spending here happens only some months; the median month would be zero.
            typical = sum(monthly) // len(monthly)
            measure = "average, as you spend here only in some months"
        if typical <= 0:
            continue
        budget = budgets.get(category.id)
        plan.items.append(
            CategorySuggestion(
                category_id=category.id,
                category_name=name,
                kind="essential" if name in ESSENTIAL_CATEGORIES else "flexible",
                typical=typical,
                last_month=monthly[0] if full_months else None,
                suggested=typical,
                current_limit=to_minor(budget.amount) if budget else None,
                current_source=budget.limit_source if budget else None,
                current_reason=budget.limit_reason if budget else None,
                measure=measure,
            )
        )
    plan.items.sort(key=lambda item: -item.typical)
    plan.typical_total = sum(item.typical for item in plan.items)

    cut = plan.typical_total - max(0, plan.room) if plan.expected_income > 0 else 0
    plan.shortfall = _distribute_cut(plan.items, cut) if cut > 0 else 0

    def money(value: int) -> str:
        return money_text(currency, value)

    for item in plan.items:
        item.suggested = _round_limit(item.suggested)
        item.reasons.append(f"A typical month for you is {money(item.typical)} ({plan.basis}, {item.measure}).")
        if item.last_month is not None and item.typical and item.last_month > item.typical * 1.25:
            item.reasons.append(f"Last month was higher than usual at {money(item.last_month)}.")
        if item.suggested < _round_limit(item.typical):
            share = round(100 * (1 - item.suggested / item.typical))
            item.reasons.append(
                f"Lowered about {share}% because expected income after bills and goal saving "
                f"leaves {money(max(0, plan.room))} for spending this month"
                + (" (essentials are trimmed least)." if item.kind == "essential" else ".")
            )
        if item.current_limit is not None:
            if item.suggested > item.current_limit:
                item.reasons.append(f"Higher than your current limit of {money(item.current_limit)}.")
            elif item.suggested < item.current_limit:
                item.reasons.append(f"Lower than your current limit of {money(item.current_limit)}.")
            else:
                item.reasons.append("Same as your current limit.")
            if item.manual_override:
                item.reasons.append("You set the current limit by hand, so it stays unless you apply this one.")
    plan.suggested_total = sum(item.suggested for item in plan.items)

    big_bills = [c for c in plan.committed if c.kind == "bill" and c.amount >= 0.1 * max(plan.expected_income, 1)]
    bill_note = (
        " Large bills this month: " + ", ".join(f"{c.name} {money(c.amount)}" for c in big_bills[:3]) + "."
        if big_bills
        else ""
    )
    if plan.expected_income <= 0:
        plan.summary = "No income was found, so each limit is your typical month."
    elif plan.shortfall > 0:
        plan.summary = (
            f"Income after bills and goal saving ({money(max(0, plan.room))}) does not cover even reduced "
            f"spending; the plan is still {money(plan.shortfall)} short. Consider pausing a goal or a bill."
            + bill_note
        )
    elif cut > 0:
        plan.summary = (
            f"Typical spending ({money(plan.typical_total)}) is more than the {money(plan.room)} left after "
            f"bills and goal saving, so flexible categories are lowered first." + bill_note
        )
    else:
        plan.summary = (
            f"Your typical spending ({money(plan.typical_total)}) fits in the {money(plan.room)} left after "
            f"bills and goal saving, leaving about {money(plan.room - plan.suggested_total)} unplanned."
            + bill_note
        )
    if status.message:
        plan.summary += " " + status.message
    plan.available = bool(plan.items)
    if not plan.items:
        plan.message = "No categorized spending was found to base limits on."
    return plan
