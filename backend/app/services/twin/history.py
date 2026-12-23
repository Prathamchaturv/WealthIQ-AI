"""Turn a user's recorded history into the inputs of the WealthIQ Twin simulation.

All money here is held as integer minor units (paise, cents): amounts are stored
with two decimals, so `amount * 100` is exact and no float ever holds money.
"""

import hashlib
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal
from statistics import median, pstdev
from typing import Literal
from uuid import UUID

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    FinancialAccount,
    RecurringBill,
    SavingsContribution,
    SavingsGoal,
    Transaction,
)
from app.services.categorization.text import normalize_text
from app.services.finance import ensure_utc
from app.services.forecasting import _current_balance

MINOR = 100
HISTORY_DAYS = 365
TRANSFER_CATEGORY = "Transfers"
# Generated rows: the demo-data loader and the synthetic sandbox provider.
GENERATED_SOURCES = frozenset({"demo_seed", "demo", "setu_sandbox"})
Quality = Literal["none", "too_little", "thin", "limited", "adequate"]

# Spread of the per-future "overall level" multiplier, by how much history there is.
LEVEL_SIGMA: dict[str, float] = {"thin": 0.35, "limited": 0.2, "adequate": 0.1}


def to_minor(amount: Decimal) -> int:
    return int((Decimal(amount) * MINOR).to_integral_value())


def from_minor(value: int | float) -> Decimal:
    return (Decimal(int(round(value))) / MINOR).quantize(Decimal("0.01"))


def add_months(day: date, months: int, preferred_day: int | None = None) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(preferred_day or day.day, monthrange(year, month)[1]))


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month


@dataclass
class IncomeStream:
    """A regular monthly payment (salary in, or rent/EMI out): scheduled on its usual day."""

    name: str
    day_of_month: int
    amounts: list[int]
    last_date: date
    next_date: date


@dataclass
class Bill:
    name: str
    amount: int
    frequency: str
    due_date: date


@dataclass
class GoalPlan:
    goal_id: UUID
    name: str
    remaining: int
    monthly: int
    target_date: date | None
    basis: str

    def eta(self, today: date, pause_months: int = 0) -> date | None:
        if self.remaining <= 0:
            return today
        if self.monthly <= 0:
            return None
        months = int((Decimal(self.remaining) / Decimal(self.monthly)).to_integral_value(ROUND_CEILING))
        return add_months(today, months + pause_months, 1)


@dataclass
class TwinHistory:
    currency: str
    today: date
    balance: int
    first_date: date | None
    history_days: int
    transaction_count: int
    spend_daily: np.ndarray
    spend_by_category: dict[str, np.ndarray]
    irregular_income_daily: np.ndarray
    streams: list[IncomeStream] = field(default_factory=list)
    expense_streams: list[IncomeStream] = field(default_factory=list)
    bills: list[Bill] = field(default_factory=list)
    goals: list[GoalPlan] = field(default_factory=list)
    matched_bill_payments: int = 0
    transfers_excluded: int = 0
    demo_share: float = 0.0

    @property
    def quality(self) -> Quality:
        if self.transaction_count == 0:
            return "none"
        if self.history_days < 21 or self.transaction_count < 10:
            return "too_little"
        if self.history_days < 60:
            return "thin"
        if self.history_days < 180:
            return "limited"
        return "adequate"

    @property
    def goal_monthly_total(self) -> int:
        return sum(goal.monthly for goal in self.goals if goal.remaining > 0)


def available_currencies(db: Session, *, user_id: UUID) -> list[str]:
    currencies = set(
        db.scalars(
            select(FinancialAccount.currency).where(
                FinancialAccount.user_id == user_id, FinancialAccount.is_active.is_(True)
            )
        )
    )
    currencies.update(
        db.scalars(select(Transaction.currency).where(Transaction.user_id == user_id).distinct())
    )
    return sorted(currencies)


def choose_currency(db: Session, *, user_id: UUID, currency: str | None) -> tuple[str, list[str]]:
    currencies = available_currencies(db, user_id=user_id)
    if currency:
        return currency, currencies
    return ("INR" if "INR" in currencies else currencies[0] if currencies else "INR"), currencies


def simulation_seed(user_id: UUID, today: date, currency: str) -> int:
    """Stable for a user, day and currency, so the numbers do not jump on every refresh."""
    digest = hashlib.sha256(f"{user_id}:{today.isoformat()}:{currency}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _text_key(transaction: Transaction) -> str:
    if transaction.counterparty_key:
        return transaction.counterparty_key
    return normalize_text(transaction.merchant or transaction.description)[:40]


def _matches_bill(transaction: Transaction, bill: RecurringBill) -> bool:
    amount = Decimal(transaction.amount)
    target = Decimal(bill.amount)
    if target <= 0:
        return False
    if bill.category_id and transaction.category_id == bill.category_id and abs(amount - target) <= target * Decimal("0.10"):
        return True
    if abs(amount - target) > target * Decimal("0.25"):
        return False
    bill_text = normalize_text(bill.name)
    text = normalize_text(f"{transaction.merchant or ''} {transaction.description}")
    if not bill_text or not text:
        return False
    bill_words = {word for word in bill_text.split() if len(word) >= 3}
    return bill_text in text or bool(bill_words & set(text.split()))


def _next_scheduled(last: date, day_of_month: int, today: date) -> date:
    candidate = add_months(last, 1, day_of_month)
    while candidate <= today:
        candidate = add_months(candidate, 1, day_of_month)
    return candidate


def _detect_streams(
    transactions: list[Transaction], today: date, *, trust_salary: bool = True
) -> tuple[list[IncomeStream], set[UUID]]:
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for transaction in transactions:
        groups[_text_key(transaction)].append(transaction)
    streams: list[IncomeStream] = []
    used: set[UUID] = set()
    for key, items in groups.items():
        items.sort(key=lambda item: item.occurred_at)
        dates = [ensure_utc(item.occurred_at).date() for item in items]
        amounts = [to_minor(item.amount) for item in items]
        months = {(day.year, day.month) for day in dates}
        recent = (today - dates[-1]).days <= 45
        is_salary = trust_salary and any(
            item.category is not None and item.category.name == "Salary" for item in items
        )
        regular = False
        if len(months) >= 2 and len(items) >= 2 and recent:
            intervals = [(later - earlier).days for earlier, later in zip(dates, dates[1:])]
            spread = pstdev(amounts) / max(1.0, sum(amounts) / len(amounts))
            regular = 25 <= median(intervals) <= 35 and spread <= 0.25
        # With thin history one salary credit is all there is; trust the Salary category.
        elif is_salary and (today - dates[-1]).days <= 40:
            regular = True
        if not regular:
            continue
        day_of_month = int(median(day.day for day in dates))
        name = (items[-1].merchant or key or items[-1].description).strip().title()[:60]
        streams.append(
            IncomeStream(
                name=name or "Regular income",
                day_of_month=day_of_month,
                amounts=amounts[-6:],
                last_date=dates[-1],
                next_date=_next_scheduled(dates[-1], day_of_month, today),
            )
        )
        used.update(item.id for item in items)
    return streams, used


def _goal_plans(db: Session, *, user_id: UUID, currency: str, today: date) -> list[GoalPlan]:
    goals = list(
        db.scalars(
            select(SavingsGoal).where(SavingsGoal.user_id == user_id, SavingsGoal.currency == currency)
        )
    )
    if not goals:
        return []
    saved = dict(
        db.execute(
            select(SavingsContribution.goal_id, func.coalesce(func.sum(SavingsContribution.amount), 0))
            .where(SavingsContribution.user_id == user_id)
            .group_by(SavingsContribution.goal_id)
        ).all()
    )
    since = datetime.combine(today - timedelta(days=90), datetime.min.time(), timezone.utc)
    recent = dict(
        db.execute(
            select(SavingsContribution.goal_id, func.coalesce(func.sum(SavingsContribution.amount), 0))
            .where(SavingsContribution.user_id == user_id, SavingsContribution.contributed_at >= since)
            .group_by(SavingsContribution.goal_id)
        ).all()
    )
    plans = []
    for goal in goals:
        remaining = max(0, to_minor(goal.target_amount) - to_minor(Decimal(saved.get(goal.id, 0))))
        if remaining == 0:
            continue
        if goal.target_date and goal.target_date > today:
            months_left = max(1, months_between(today, goal.target_date))
            monthly = -(-remaining // months_left)
            basis = f"to reach it by {goal.target_date.strftime('%b %Y')}"
        elif recent.get(goal.id):
            monthly = to_minor(Decimal(recent[goal.id])) // 3
            basis = "your average contribution over the last 3 months"
        else:
            monthly = 0
            basis = "no target date or recent contributions"
        plans.append(
            GoalPlan(goal.id, goal.name, remaining, min(monthly, remaining), goal.target_date, basis)
        )
    return plans


def load_history(
    db: Session, *, user_id: UUID, currency: str, today: date | None = None
) -> TwinHistory:
    today = today or datetime.now(timezone.utc).date()
    window_start = today - timedelta(days=HISTORY_DAYS - 1)
    transactions = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user_id,
                Transaction.currency == currency,
                Transaction.occurred_at >= datetime.combine(window_start, datetime.min.time(), timezone.utc),
                Transaction.occurred_at < datetime.combine(today + timedelta(days=1), datetime.min.time(), timezone.utc),
            )
            .order_by(Transaction.occurred_at)
        ).unique()
    )
    bills = list(
        db.scalars(
            select(RecurringBill).where(
                RecurringBill.user_id == user_id,
                RecurringBill.currency == currency,
                RecurringBill.is_active.is_(True),
            )
        )
    )
    balance = to_minor(_current_balance(db, user_id=user_id, currency=currency))
    goals = _goal_plans(db, user_id=user_id, currency=currency, today=today)
    bill_list = [Bill(bill.name, to_minor(bill.amount), bill.frequency, bill.due_date) for bill in bills]

    transfers = [t for t in transactions if t.category is not None and t.category.name == TRANSFER_CATEGORY]
    transfer_ids = {t.id for t in transfers}
    kept = [t for t in transactions if t.id not in transfer_ids]
    if not kept:
        empty = np.zeros(0, dtype=np.int64)
        return TwinHistory(currency, today, balance, None, 0, 0, empty, {}, empty, bills=bill_list, goals=goals, transfers_excluded=len(transfers))

    first_date = ensure_utc(kept[0].occurred_at).date()
    days = (today - first_date).days + 1
    spend = np.zeros(days, dtype=np.int64)
    by_category: dict[str, np.ndarray] = {}
    irregular = np.zeros(days, dtype=np.int64)

    income = [t for t in kept if t.direction == "income"]
    streams, stream_ids = _detect_streams(income, today)
    # Tracked bills are fixed events; past payments of them are left out of the replay.
    bill_payment_ids = {
        t.id for t in kept if t.direction == "expense" and any(_matches_bill(t, bill) for bill in bills)
    }
    matched = len(bill_payment_ids)
    # Untracked monthly payments such as rent or an EMI are scheduled too. Replaying them
    # from random weeks would put zero, two or three rents into one simulated month.
    expense_streams, detected_ids = _detect_streams(
        [t for t in kept if t.direction == "expense" and t.id not in bill_payment_ids],
        today,
        trust_salary=False,
    )
    expense_stream_ids = bill_payment_ids | detected_ids
    for transaction in kept:
        index = (ensure_utc(transaction.occurred_at).date() - first_date).days
        amount = to_minor(transaction.amount)
        if transaction.direction == "income":
            if transaction.id not in stream_ids:
                irregular[index] += amount
            continue
        if transaction.id in expense_stream_ids:
            continue
        spend[index] += amount
        name = transaction.category.name if transaction.category else "Uncategorized"
        by_category.setdefault(name, np.zeros(days, dtype=np.int64))[index] += amount

    return TwinHistory(
        currency=currency,
        today=today,
        balance=balance,
        first_date=first_date,
        history_days=days,
        transaction_count=len(kept),
        spend_daily=spend,
        spend_by_category=by_category,
        irregular_income_daily=irregular,
        streams=streams,
        expense_streams=expense_streams,
        bills=bill_list,
        goals=goals,
        matched_bill_payments=matched,
        transfers_excluded=len(transfers),
        demo_share=sum(t.source in GENERATED_SOURCES for t in kept) / len(kept),
    )
