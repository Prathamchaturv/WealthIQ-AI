"""Surplus after bills and budgets, and a suggested split of it across savings goals.

Accepting a suggestion records contributions in WealthIQ's ledger only. No money moves.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Budget,
    SavingsContribution,
    SavingsGoal,
    SurplusSuggestion,
    SurplusSuggestionItem,
    Transaction,
)
from app.services.budgeting import build_budget_plan, month_bounds
from app.services.planning import advance_due_date
from app.services.twin import build_twin
from app.services.twin.decisions import RISK_LIMIT, RISK_WINDOW_DAYS, max_spend_today, safe_to_spend
from app.services.twin.history import from_minor, to_minor
from app.services.twin.report import data_status, money_text, percent_text
from app.services.twin.simulation import ALERT_HORIZON_DAYS, earliest_risk_day

CONTRIBUTION_NOTE = "Surplus allocation (recorded in WealthIQ only, no money moved)"
UNIT = 100  # one whole currency unit in minor units
STEP = 10 * UNIT  # suggestions are whole multiples of 10 currency units


@dataclass
class SurplusLine:
    label: str
    amount: int  # minor units; negative lines are deductions


@dataclass
class GoalShare:
    goal_id: UUID
    goal_name: str
    amount: int
    reason: str


@dataclass
class SurplusPlan:
    currency: str
    surplus: int
    window_end: date
    explanation: str
    lines: list[SurplusLine] = field(default_factory=list)
    shares: list[GoalShare] = field(default_factory=list)
    data_message: str | None = None
    is_mostly_demo_data: bool = False


def _bills_due(history, start: date, end: date) -> int:
    total = 0
    for bill in history.bills:
        due = bill.due_date
        if due < start:
            total += bill.amount  # overdue, still to pay
        while due <= end:
            if due >= start:
                total += bill.amount
            due = advance_due_date(due, bill.frequency, due)
    return total


def _regular_payments_due(history, start: date, end: date) -> int:
    total = 0
    for stream in history.expense_streams:
        due = stream.next_date
        if start <= due <= end:
            total += sorted(stream.amounts)[len(stream.amounts) // 2]
    return total


def _remaining_budgets(db: Session, *, user_id: UUID, currency: str, plan, today: date) -> int:
    """What is still allowed this month: limit minus spent, using suggested limits where none is set."""
    month_start, month_end = month_bounds(today)
    budgets = {
        budget.category_id: to_minor(budget.amount)
        for budget in db.scalars(
            select(Budget).where(
                Budget.user_id == user_id,
                Budget.currency == currency,
                Budget.period_start == month_start,
            )
        )
    }
    limits = dict(budgets)
    for item in plan.items:
        limits.setdefault(item.category_id, item.suggested)
    if not limits:
        return 0
    spent = dict(
        db.execute(
            select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount), 0))
            .where(
                Transaction.user_id == user_id,
                Transaction.currency == currency,
                Transaction.direction == "expense",
                Transaction.category_id.in_(list(limits)),
                Transaction.occurred_at >= datetime.combine(month_start, time.min, timezone.utc),
                Transaction.occurred_at < datetime.combine(month_end, time.min, timezone.utc),
            )
            .group_by(Transaction.category_id)
        ).all()
    )
    return sum(max(0, limit - to_minor(Decimal(spent.get(category_id, 0)))) for category_id, limit in limits.items())


def _allocate(
    db: Session, *, user_id: UUID, currency: str, surplus: int, history, today: date
) -> list[GoalShare]:
    goals = list(
        db.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == user_id, SavingsGoal.currency == currency)
            .order_by(SavingsGoal.created_at)
        )
    )
    plans = {plan.goal_id: plan for plan in history.goals}
    open_goals = [goal for goal in goals if goal.id in plans]  # plans exist only for unfinished goals
    if not open_goals or surplus <= 0:
        return []
    month_start, _ = month_bounds(today)
    this_month = dict(
        db.execute(
            select(SavingsContribution.goal_id, func.coalesce(func.sum(SavingsContribution.amount), 0))
            .where(
                SavingsContribution.user_id == user_id,
                SavingsContribution.contributed_at >= datetime.combine(month_start, time.min, timezone.utc),
            )
            .group_by(SavingsContribution.goal_id)
        ).all()
    )
    open_goals.sort(key=lambda goal: (goal.target_date is None, goal.target_date or date.max))
    amounts: dict[UUID, int] = {goal.id: 0 for goal in open_goals}
    reasons: dict[UUID, list[str]] = {goal.id: [] for goal in open_goals}
    left = surplus
    # 1. Catch up this month's planned saving for goals with a target date, earliest first.
    for goal in open_goals:
        plan = plans[goal.id]
        if goal.target_date is None or plan.monthly <= 0:
            continue
        needed = max(0, plan.monthly - to_minor(Decimal(this_month.get(goal.id, 0))))
        give = min(needed, left, plan.remaining)
        if give > 0:
            amounts[goal.id] += give
            left -= give
            reasons[goal.id].append(
                f"covers this month's {money_text(currency, give)} needed {plan.basis}"
            )
    # 2. Share what is left in proportion to how much each goal still needs.
    room = {goal.id: plans[goal.id].remaining - amounts[goal.id] for goal in open_goals}
    total_room = sum(room.values())
    if left > 0 and total_room > 0:
        for goal in open_goals:
            give = min(room[goal.id], left * room[goal.id] // total_room)
            if give > 0:
                amounts[goal.id] += give
                lead = "plus a share" if reasons[goal.id] else "a share"
                reasons[goal.id].append(
                    f"{lead} of the extra, in proportion to the {money_text(currency, room[goal.id])} it still needs"
                )
    shares = []
    for goal in open_goals:
        amount = amounts[goal.id] // UNIT * UNIT  # whole currency units
        if amount <= 0:
            continue
        reason = "; ".join(reasons[goal.id])
        shares.append(GoalShare(goal.id, goal.name, amount, (reason[:1].upper() + reason[1:])[:300]))
    return shares


def build_surplus_plan(
    db: Session, *, user_id: UUID, currency: str | None = None, today: date | None = None
) -> SurplusPlan:
    today = today or datetime.now(timezone.utc).date()
    history, simulation, _ = build_twin(db, user_id=user_id, currency=currency, today=today)  # same futures as afford()
    currency = history.currency
    status = data_status(history)
    safe = safe_to_spend(simulation, history)
    _, month_end = month_bounds(today)
    window_end = safe.next_income_date - timedelta(days=1) if safe.next_income_date else month_end - timedelta(days=1)
    window_end = max(today, window_end)

    def money(value: int) -> str:
        return money_text(currency, value)

    plan_kwargs = {
        "currency": currency,
        "window_end": window_end,
        "data_message": status.message,
        "is_mostly_demo_data": status.is_mostly_demo_data,
    }
    if simulation is None or safe.amount is None:
        return SurplusPlan(
            surplus=0,
            explanation=status.message or "Not enough history to find a surplus yet.",
            **plan_kwargs,
        )

    risk_index = earliest_risk_day(simulation)
    if risk_index is not None and risk_index < ALERT_HORIZON_DAYS:
        # Never suggest moving money aside while the Twin warns of a shortfall.
        risk_day = simulation.start + timedelta(days=risk_index)
        by_then = float((simulation.balances[:, : risk_index + 1].min(axis=1) < 0).mean())
        return SurplusPlan(
            surplus=0,
            explanation=(
                f"Hold off for now: in {percent_text(by_then)} of simulated futures your balance goes below "
                f"zero by {risk_day.strftime('%d %b %Y')}. Keep this money as a buffer; a surplus will be "
                "suggested again once that risk drops below 10%."
            ),
            **plan_kwargs,
        )

    budget_plan = build_budget_plan(db, user_id=user_id, currency=currency, today=today)
    bills = _bills_due(history, today, window_end)
    regular = _regular_payments_due(history, today, window_end)
    budgets_left = _remaining_budgets(db, user_id=user_id, currency=currency, plan=budget_plan, today=today)
    # Keep one ordinary month (typical spending plus bills and regular payments) in the account,
    # so moving money to goals never leaves nothing for the next month.
    buffer = budget_plan.typical_total + sum(
        item.amount for item in budget_plan.committed if item.kind != "goal"
    )
    after_commitments = history.balance - bills - regular - budgets_left - buffer
    # The same test as "Can I afford this?": the most that could leave the account today while the
    # chance of going below zero in the next 90 days stays at 5% or less.
    risk_cap = max_spend_today(simulation)
    surplus = max(0, min(after_commitments, risk_cap)) // STEP * STEP
    until = window_end.strftime("%d %b %Y")
    lines = [
        SurplusLine("Balance today", history.balance),
        SurplusLine(f"Bills due by {until}", -bills),
        SurplusLine(f"Regular payments due by {until}", -regular),
        SurplusLine("Budget still unspent this month", -budgets_left),
        SurplusLine("Safety buffer: one typical month of spending and bills", -buffer),
        SurplusLine("Left after bills, budgets and buffer", after_commitments),
        SurplusLine(f"Twin limit (keeps the {RISK_WINDOW_DAYS}-day shortfall risk at {round(RISK_LIMIT * 100)}% or less)", risk_cap),
    ]
    if surplus <= 0:
        explanation = (
            f"No surplus right now: after bills, regular payments, the rest of this month's budgets and a "
            f"one-month safety buffer, "
            f"{money(max(0, after_commitments))} would be left, and the Twin allows {money(max(0, risk_cap))} "
            f"while keeping the {RISK_WINDOW_DAYS}-day shortfall risk at {round(RISK_LIMIT * 100)}% or less."
        )
        return SurplusPlan(surplus=0, explanation=explanation, lines=lines, **plan_kwargs)
    shares = _allocate(db, user_id=user_id, currency=currency, surplus=surplus, history=history, today=today)
    limited_by = (
        "the Twin's risk limit sets" if risk_cap < after_commitments else "bills, budgets and the buffer set"
    )
    explanation = (
        f"You can set aside about {money(surplus)} now. That is the smaller of what is left after bills, "
        f"regular payments, this month's budgets and a one-month safety buffer ({money(after_commitments)}) "
        f"and what the Twin says could leave the account today with the chance of running short in the next "
        f"{RISK_WINDOW_DAYS} days kept at {round(RISK_LIMIT * 100)}% or less ({money(risk_cap)}); "
        f"here {limited_by} the limit."
    )
    if not shares:
        explanation += " Add a savings goal to put it to work."
    elif surplus - sum(share.amount for share in shares) >= STEP:
        explanation += " Your goals need less than that, so the rest stays unallocated."
    return SurplusPlan(surplus=surplus, explanation=explanation, lines=lines, shares=shares, **plan_kwargs)


def record_suggestion(db: Session, *, user_id: UUID, plan: SurplusPlan) -> SurplusSuggestion | None:
    """Store the suggestion (once per identical result per day) and expire older pending ones."""
    if not plan.shares:
        return None
    signature = [(share.goal_id, share.amount) for share in plan.shares]
    pending = list(
        db.scalars(
            select(SurplusSuggestion).where(
                SurplusSuggestion.user_id == user_id,
                SurplusSuggestion.currency == plan.currency,
                SurplusSuggestion.status == "suggested",
            )
        )
    )
    today = datetime.now(timezone.utc).date()
    for suggestion in pending:
        created = suggestion.created_at
        created_day = (created if created.tzinfo else created.replace(tzinfo=timezone.utc)).date()
        same = [(item.goal_id, to_minor(item.suggested_amount)) for item in suggestion.items] == signature
        if same and created_day == today and to_minor(suggestion.surplus_amount) == plan.surplus:
            return suggestion
    now = datetime.now(timezone.utc)
    for suggestion in pending:
        suggestion.status = "expired"
        suggestion.decided_at = now
    suggestion = SurplusSuggestion(
        user_id=user_id,
        currency=plan.currency,
        surplus_amount=from_minor(plan.surplus),
        status="suggested",
        explanation=plan.explanation,
        created_at=now,
    )
    suggestion.items = [
        SurplusSuggestionItem(
            goal_id=share.goal_id,
            goal_name=share.goal_name,
            position=index,
            suggested_amount=from_minor(share.amount),
            reason=share.reason,
        )
        for index, share in enumerate(plan.shares)
    ]
    db.add(suggestion)
    db.flush()
    return suggestion


class SuggestionStateError(Exception):
    pass


def accept_suggestion(
    db: Session,
    *,
    user_id: UUID,
    suggestion: SurplusSuggestion,
    amounts: dict[UUID, Decimal] | None = None,
) -> int:
    """Record one contribution per goal. Amounts may be lowered (or set to 0) but not raised."""
    if suggestion.status != "suggested":
        raise SuggestionStateError(f"This suggestion was already {suggestion.status}.")
    now = datetime.now(timezone.utc)
    created = 0
    for item in suggestion.items:
        amount = item.suggested_amount if amounts is None else amounts.get(item.id, Decimal("0"))
        if amount > item.suggested_amount:
            raise SuggestionStateError(f"{item.goal_name}: amount is more than suggested.")
        item.accepted_amount = amount
        if amount <= 0 or item.goal_id is None:
            item.accepted_amount = Decimal("0.00")
            continue
        goal = db.scalar(
            select(SavingsGoal).where(SavingsGoal.id == item.goal_id, SavingsGoal.user_id == user_id)
        )
        if goal is None:
            item.accepted_amount = Decimal("0.00")
            continue
        contribution = SavingsContribution(
            user_id=user_id,
            goal_id=goal.id,
            amount=amount,
            note=CONTRIBUTION_NOTE,
            contributed_at=now,
        )
        db.add(contribution)
        db.flush()
        item.contribution_id = contribution.id
        created += 1
    suggestion.status = "accepted"
    suggestion.decided_at = now
    return created
