from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import and_, func, select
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
from app.schemas.insights import (
    FinancialInsightResponse,
    InsightSeverity,
    InsightType,
)
from app.services.forecasting import cash_flow_forecast
from app.services.planning import _merchant_key

# Money leaks: many small payments to one merchant in 30 days.
LEAK_MIN_COUNT = 5
LEAK_MAX_SINGLE_SHARE = Decimal("0.03")  # each payment is small next to the month's spending
LEAK_MIN_TOTAL_SHARE = Decimal("0.03")  # but together they matter
LEAK_LIMIT = 3
NOT_LEAKS = frozenset({"Transfers", "Housing", "Investments", "Utilities", "Education", "Healthcare"})
# Price rises: a stable recurring charge whose latest payment is higher.
PRICE_STABLE_SPREAD = Decimal("1.05")
PRICE_MIN_RISE = Decimal("1.03")
PRICE_MAX_RISE = Decimal("2.5")
PRICE_INTERVALS = {"month": (25, 35, 12), "quarter": (85, 100, 4), "year": (350, 380, 1)}

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MONTH_DAYS = Decimal("30.4375")


def _money(amount: Decimal | int | None) -> Decimal:
    return Decimal(amount or ZERO).quantize(CENT, rounding=ROUND_HALF_UP)


def _month_start(value: date, offset: int = 0) -> date:
    month_index = value.year * 12 + value.month - 1 + offset
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


def _at_midnight(value: date) -> datetime:
    return datetime.combine(value, time.min, timezone.utc)


def _insight(
    *,
    insight_id: str,
    title: str,
    description: str,
    insight_type: InsightType,
    severity: InsightSeverity,
    supporting_data: dict[str, str | int],
    suggested_action: str,
    today: date,
    currency: str,
) -> FinancialInsightResponse:
    return FinancialInsightResponse(
        id=insight_id,
        title=title,
        description=description,
        insight_type=insight_type,
        severity=severity,
        supporting_data=supporting_data,
        suggested_action=suggested_action,
        created_at=datetime.combine(today, time.min, timezone.utc),
        currency=currency,
    )


def _category_spend(
    db: Session,
    *,
    user_id: UUID,
    start: date,
    end: date,
) -> list[tuple[UUID | None, str | None, str, Decimal]]:
    statement = (
        select(
            Transaction.category_id,
            UserCategory.name,
            Transaction.currency,
            func.sum(Transaction.amount),
        )
        .outerjoin(
            UserCategory,
            and_(
                UserCategory.id == Transaction.category_id,
                UserCategory.user_id == Transaction.user_id,
            ),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.direction == "expense",
            Transaction.occurred_at >= _at_midnight(start),
            Transaction.occurred_at < _at_midnight(end),
        )
        .group_by(Transaction.category_id, UserCategory.name, Transaction.currency)
    )
    return [
        (category_id, name, currency, _money(amount))
        for category_id, name, currency, amount in db.execute(statement)
    ]


def _expense_total(
    db: Session,
    *,
    user_id: UUID,
    start: date,
    end: date,
    currency: str,
    category_id: UUID | None = None,
) -> Decimal:
    filters = [
        Transaction.user_id == user_id,
        Transaction.direction == "expense",
        Transaction.currency == currency,
        Transaction.occurred_at >= _at_midnight(start),
        Transaction.occurred_at < _at_midnight(end),
    ]
    if category_id is not None:
        filters.append(Transaction.category_id == category_id)
    amount = db.scalar(
        select(money_sum(Transaction.amount)).where(*filters)
    )
    return _money(amount)


def _income_total(
    db: Session,
    *,
    user_id: UUID,
    start: date,
    end: date,
    currency: str,
) -> Decimal:
    amount = db.scalar(
        select(money_sum(Transaction.amount)).where(
            Transaction.user_id == user_id,
            Transaction.direction == "income",
            Transaction.currency == currency,
            Transaction.occurred_at >= _at_midnight(start),
            Transaction.occurred_at < _at_midnight(end),
        )
    )
    return _money(amount)


def generate_financial_insights(
    db: Session,
    *,
    user_id: UUID,
    today: date | None = None,
) -> list[FinancialInsightResponse]:
    analysis_date = today or datetime.now(timezone.utc).date()
    insights: list[FinancialInsightResponse] = []
    current_month = _month_start(analysis_date)
    previous_month = _month_start(analysis_date, -1)
    next_month = _month_start(analysis_date, 1)

    previous_spend = {
        (category_id, currency): (name, amount)
        for category_id, name, currency, amount in _category_spend(
            db, user_id=user_id, start=previous_month, end=current_month
        )
    }
    current_spend = {
        (category_id, currency): (name, amount)
        for category_id, name, currency, amount in _category_spend(
            db, user_id=user_id, start=current_month, end=next_month
        )
    }
    for (category_id, currency), (name, amount) in current_spend.items():
        old_name, prior = previous_spend.get((category_id, currency), (name, ZERO))
        increase = amount - prior
        if increase < Decimal("500") or (prior > ZERO and amount < prior * Decimal("1.2")):
            continue
        change = (
            (increase / prior * Decimal(100)).quantize(Decimal("0.1"))
            if prior > ZERO
            else None
        )
        category_name = name or old_name or "Uncategorized"
        insights.append(
            _insight(
                insight_id=f"spending:{currency}:{category_id or 'uncategorized'}",
                title=f"{category_name} spending has increased",
                description=(
                    f"You have spent {currency} {amount:.2f} on {category_name} this month, "
                    f"compared with {currency} {prior:.2f} last month."
                ),
                insight_type="spending_trend",
                severity="medium",
                supporting_data={
                    "category": category_name,
                    "current_month": str(amount),
                    "previous_month": str(prior),
                    "increase": str(increase),
                    "change_percent": str(change) if change is not None else "new category",
                },
                suggested_action="Review recent transactions in this category and adjust your plan if needed.",
                today=analysis_date,
                currency=currency,
            )
        )

    budget_rows = db.execute(
        select(Budget, UserCategory.name)
        .join(
            UserCategory,
            and_(
                UserCategory.id == Budget.category_id,
                UserCategory.user_id == Budget.user_id,
            ),
        )
        .where(
            Budget.user_id == user_id,
            Budget.period_start <= analysis_date,
            Budget.period_end > analysis_date,
        )
    )
    for budget, category_name in budget_rows:
        spent = _expense_total(
            db,
            user_id=user_id,
            start=budget.period_start,
            end=min(analysis_date + timedelta(days=1), budget.period_end),
            currency=budget.currency,
            category_id=budget.category_id,
        )
        percentage = spent / budget.amount * 100 if budget.amount > ZERO else ZERO
        if percentage < 80:
            continue
        exceeded = percentage >= 100
        budget_status = "exceeded" if exceeded else "approaching"
        insights.append(
            _insight(
                insight_id=f"budget:{budget.id}:{analysis_date:%Y-%m}:{budget_status}",
                title=f"{category_name} budget {'exceeded' if exceeded else 'nearly reached'}",
                description=(
                    f"{category_name} spending is {percentage:.0f}% of its "
                    f"{budget.currency} {budget.amount:.2f} monthly limit."
                ),
                insight_type="budget_warning",
                severity="high" if exceeded else "medium",
                supporting_data={
                    "category": category_name,
                    "spent": str(spent),
                    "budget": str(budget.amount),
                    "percentage_used": str(percentage.quantize(Decimal("0.1"))),
                    "remaining": str(_money(budget.amount - spent)),
                },
                suggested_action=(
                    "Review this month's purchases and consider pausing discretionary spending in this category."
                    if exceeded
                    else "Check upcoming purchases in this category to stay within the limit."
                ),
                today=analysis_date,
                currency=budget.currency,
            )
        )

    active_bills = list(
        db.scalars(
            select(RecurringBill).where(
                RecurringBill.user_id == user_id,
                RecurringBill.is_active.is_(True),
            )
        )
    )
    for bill in active_bills:
        days_until_due = (bill.due_date - analysis_date).days
        if days_until_due > 7:
            continue
        overdue = days_until_due < 0
        insights.append(
            _insight(
                insight_id=f"bill:{bill.id}:{bill.due_date.isoformat()}",
                title=f"{bill.name} is {'overdue' if overdue else 'coming due'}",
                description=(
                    f"{bill.name} for {bill.currency} {bill.amount:.2f} was due "
                    f"{abs(days_until_due)} day(s) ago."
                    if overdue
                    else f"{bill.name} for {bill.currency} {bill.amount:.2f} is due in {days_until_due} day(s)."
                ),
                insight_type="bill_risk",
                severity="high" if overdue else "medium",
                supporting_data={
                    "bill": bill.name,
                    "amount": str(bill.amount),
                    "due_date": bill.due_date.isoformat(),
                    "days_until_due": days_until_due,
                },
                suggested_action="Review the bill and update its due date after recording payment.",
                today=analysis_date,
                currency=bill.currency,
            )
        )

    currencies = {
        account.currency
        for account in db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.is_active.is_(True),
            )
        )
    }
    currencies.update(
        db.scalars(
            select(Transaction.currency)
            .where(Transaction.user_id == user_id)
            .distinct()
        )
    )
    currencies.update(bill.currency for bill in active_bills)
    for currency in sorted(currencies):
        forecast = cash_flow_forecast(
            db,
            user_id=user_id,
            horizon="30d",
            currency=currency,
            today=analysis_date,
        )
        negative_points = [
            point for point in forecast.forecast
            if point.ending_balance is not None and point.ending_balance < ZERO
        ]
        if negative_points:
            first_negative = negative_points[0]
            insights.append(
                _insight(
                    insight_id=f"cashflow-negative:{currency}:{analysis_date.isoformat()}",
                    title="Projected balance may become negative",
                    description=(
                        f"Your trend-based forecast reaches {currency} "
                        f"{first_negative.ending_balance:.2f} on {first_negative.period_start:%b %d}. "
                        "Actual results may differ."
                    ),
                    insight_type="cash_flow",
                    severity="high",
                    supporting_data={
                        "projected_balance": str(first_negative.ending_balance),
                        "projected_date": first_negative.period_start.isoformat(),
                        "forecast_method": forecast.method_label,
                    },
                    suggested_action="Review upcoming expenses and consider delaying non-essential purchases.",
                    today=analysis_date,
                    currency=currency,
                )
            )

        due_bills = [
            bill for bill in active_bills
            if bill.currency == currency
            and analysis_date <= bill.due_date <= analysis_date + timedelta(days=30)
        ]
        if due_bills:
            latest_due = max(bill.due_date for bill in due_bills)
            projected = next(
                (
                    point.ending_balance
                    for point in forecast.forecast
                    if point.period_start >= latest_due and point.ending_balance is not None
                ),
                forecast.projected_ending_balance,
            )
            obligations = sum((bill.amount for bill in due_bills), ZERO)
            if projected < obligations:
                insights.append(
                    _insight(
                        insight_id=f"bill-cashflow:{currency}:{analysis_date.isoformat()}",
                        title="Upcoming bills may exceed projected funds",
                        description=(
                            f"Your forecast balance near {latest_due:%b %d} is {currency} "
                            f"{projected:.2f}, while bills due in the next 30 days total "
                            f"{currency} {obligations:.2f}."
                        ),
                        insight_type="cash_flow",
                        severity="high",
                        supporting_data={
                            "projected_balance": str(projected),
                            "upcoming_bill_total": str(_money(obligations)),
                            "bill_count": len(due_bills),
                            "latest_due_date": latest_due.isoformat(),
                            "forecast_method": forecast.method_label,
                        },
                        suggested_action="Review bill dates and your planned spending; this estimate is not a guarantee.",
                        today=analysis_date,
                        currency=currency,
                    )
                )

    for currency in sorted(currencies):
        recent_start = analysis_date - timedelta(days=29)
        previous_start = analysis_date - timedelta(days=59)
        current_expenses = _expense_total(
            db, user_id=user_id, start=recent_start, end=analysis_date + timedelta(days=1), currency=currency
        )
        prior_expenses = _expense_total(
            db, user_id=user_id, start=previous_start, end=recent_start, currency=currency
        )
        recent_income = _income_total(
            db, user_id=user_id, start=recent_start, end=analysis_date + timedelta(days=1), currency=currency
        )
        saved_difference = prior_expenses - current_expenses
        if (
            prior_expenses >= Decimal("1000")
            and saved_difference >= Decimal("500")
            and current_expenses < prior_expenses * Decimal("0.8")
            and recent_income > current_expenses
        ):
            insights.append(
                _insight(
                    insight_id=f"savings-opportunity:{currency}:{analysis_date.isoformat()}",
                    title="Recent spending leaves room to save",
                    description=(
                        f"Expenses over the last 30 days were {currency} {current_expenses:.2f}, "
                        f"down {currency} {saved_difference:.2f} from the previous 30 days. "
                        "If this reflects a lasting change, some of the difference could support a savings goal."
                    ),
                    insight_type="savings_opportunity",
                    severity="low",
                    supporting_data={
                        "recent_30_day_expenses": str(current_expenses),
                        "previous_30_day_expenses": str(prior_expenses),
                        "difference": str(saved_difference),
                        "recent_30_day_income": str(recent_income),
                    },
                    suggested_action="Consider directing a manageable portion of the difference toward a savings goal.",
                    today=analysis_date,
                    currency=currency,
                )
            )

    goals = list(
        db.scalars(
            select(SavingsGoal).where(
                SavingsGoal.user_id == user_id,
                SavingsGoal.target_date.is_not(None),
                SavingsGoal.target_date >= analysis_date,
            )
        )
    )
    currencies.update(goal.currency for goal in goals)
    for goal in goals:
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
            continue
        saved = sum((contribution.amount for contribution in contributions), ZERO)
        first_contribution = contributions[0].contributed_at
        first_date = (
            first_contribution.replace(tzinfo=timezone.utc)
            if first_contribution.tzinfo is None
            else first_contribution.astimezone(timezone.utc)
        ).date()
        elapsed_days = (analysis_date - first_date).days
        months_remaining = max(
            Decimal("1"),
            Decimal((goal.target_date - analysis_date).days) / MONTH_DAYS,
        )
        if elapsed_days < 30 or saved >= goal.target_amount:
            continue
        elapsed_months = Decimal(elapsed_days) / MONTH_DAYS
        actual_monthly = saved / elapsed_months
        needed_monthly = (goal.target_amount - saved) / months_remaining
        if needed_monthly <= ZERO:
            continue
        ahead = actual_monthly > needed_monthly * Decimal("1.1")
        if not ahead and actual_monthly >= needed_monthly * Decimal("0.9"):
            continue
        insights.append(
            _insight(
                insight_id=f"goal-pacing:{goal.id}:{analysis_date:%Y-%m}",
                title=(
                    f"{goal.name} is progressing ahead of target pace"
                    if ahead
                    else f"{goal.name} is progressing below target pace"
                ),
                description=(
                    f"Recent contributions average {goal.currency} {actual_monthly:.2f} per month; "
                    f"about {goal.currency} {needed_monthly:.2f} per month is needed to reach "
                    f"the target by {goal.target_date:%b %d, %Y}."
                ),
                insight_type="goal_pacing",
                severity="low" if ahead else "medium",
                supporting_data={
                    "goal": goal.name,
                    "saved": str(_money(saved)),
                    "target": str(goal.target_amount),
                    "actual_monthly_contribution": str(_money(actual_monthly)),
                    "needed_monthly_contribution": str(_money(needed_monthly)),
                    "target_date": goal.target_date.isoformat(),
                },
                suggested_action=(
                    "Your current contribution pace is ahead of the required rate; continue only at a level that remains comfortable."
                    if ahead
                    else "Review whether your contribution plan or target date still fits your priorities."
                ),
                today=analysis_date,
                currency=goal.currency,
            )
        )

    subscription_bills = [
        bill for bill in active_bills
        if bill.category is not None
        and bill.category.name.casefold() == "subscriptions"
    ]
    if subscription_bills:
        bill = max(subscription_bills, key=lambda item: item.amount)
        insights.append(
            _insight(
                insight_id=f"subscription-review:{bill.id}",
                title=f"Review your {bill.name} subscription",
                description=(
                    f"This recurring charge is {bill.currency} {bill.amount:.2f} "
                    f"{bill.frequency}. Transaction records cannot show whether you still use it."
                ),
                insight_type="subscription_review",
                severity="low",
                supporting_data={
                    "subscription": bill.name,
                    "amount": str(bill.amount),
                    "frequency": bill.frequency,
                    "next_due_date": bill.due_date.isoformat(),
                },
                suggested_action="Check whether this subscription still matches your needs before its next renewal.",
                today=analysis_date,
                currency=bill.currency,
            )
        )

    insights.extend(_money_leaks(db, user_id=user_id, today=analysis_date))
    insights.extend(_price_increases(db, user_id=user_id, today=analysis_date))

    return sorted(
        insights,
        key=lambda item: (
            {"high": 0, "medium": 1, "low": 2}[item.severity],
            item.title.casefold(),
        ),
    )


def _display_name(transactions: list[Transaction]) -> str:
    latest = transactions[-1]
    return (latest.merchant or latest.description).strip()[:60]


def _money_leaks(db: Session, *, user_id: UUID, today: date) -> list[FinancialInsightResponse]:
    """Small, frequent payments to one merchant that add up over a month."""
    start = today - timedelta(days=29)
    rows = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user_id,
                Transaction.direction == "expense",
                Transaction.occurred_at >= _at_midnight(start),
                Transaction.occurred_at < _at_midnight(today + timedelta(days=1)),
            )
            .order_by(Transaction.occurred_at)
        ).unique()
    )
    totals: dict[str, Decimal] = {}
    groups: dict[tuple[str, str], list[Transaction]] = {}
    for transaction in rows:
        category = transaction.category.name if transaction.category else None
        if category == "Transfers":
            continue
        totals[transaction.currency] = totals.get(transaction.currency, ZERO) + transaction.amount
        if category in NOT_LEAKS or transaction.is_recurring:
            continue
        key = transaction.counterparty_key or _merchant_key(transaction)
        if key:
            groups.setdefault((transaction.currency, key), []).append(transaction)
    found = []
    for (currency, key), items in groups.items():
        month_total = totals[currency]
        amounts = sorted(item.amount for item in items)
        typical = amounts[len(amounts) // 2]
        total = sum(amounts, ZERO)
        if (
            len(items) < LEAK_MIN_COUNT
            or month_total <= ZERO
            or typical > month_total * LEAK_MAX_SINGLE_SHARE
            or total < month_total * LEAK_MIN_TOTAL_SHARE
        ):
            continue
        found.append((total, currency, key, items))
    insights = []
    for total, currency, key, items in sorted(found, key=lambda row: -row[0])[:LEAK_LIMIT]:
        name = _display_name(items)
        share = total / totals[currency] * 100
        average = _money(total / len(items))
        yearly = _money(total * 12)
        insights.append(
            _insight(
                insight_id=f"money-leak:{currency}:{key[:60]}:{today:%Y-%m}",
                title=f"Small payments to {name} add up",
                description=(
                    f"You paid {name} {len(items)} times in the last 30 days, about {currency} {average:,.2f} "
                    f"each and {currency} {_money(total):,.2f} in total ({share:.0f}% of your spending). "
                    f"At this pace that is about {currency} {yearly:,.2f} a year."
                ),
                insight_type="money_leak",
                severity="medium" if share >= 8 else "low",
                supporting_data={
                    "merchant": name,
                    "payments_last_30_days": len(items),
                    "monthly_total": str(_money(total)),
                    "average_payment": str(average),
                    "share_of_spending_percent": str(share.quantize(Decimal("0.1"))),
                    "yearly_at_this_pace": str(yearly),
                },
                suggested_action=(
                    f"Decide on a monthly amount for {name}, or set a budget for its category, "
                    "and check it on the Budgets page."
                ),
                today=today,
                currency=currency,
            )
        )
    return insights


def _price_increases(db: Session, *, user_id: UUID, today: date) -> list[FinancialInsightResponse]:
    """A recurring charge that was stable for at least two payments and then went up."""
    start = today - timedelta(days=400)
    rows = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.direction == "expense",
                Transaction.occurred_at >= _at_midnight(start),
                Transaction.occurred_at < _at_midnight(today + timedelta(days=1)),
            )
            .order_by(Transaction.occurred_at)
        )
    )
    groups: dict[tuple[str, str], list[Transaction]] = {}
    for transaction in rows:
        key = _merchant_key(transaction)
        if key:
            groups.setdefault((transaction.currency, key), []).append(transaction)
    insights = []
    for (currency, key), items in groups.items():
        if len(items) < 3:
            continue
        dates = [item.occurred_at.date() for item in items]
        intervals = sorted((b - a).days for a, b in zip(dates, dates[1:]))
        interval = intervals[len(intervals) // 2]
        period = next(
            (name for name, (low, high, _) in PRICE_INTERVALS.items() if low <= interval <= high),
            None,
        )
        if period is None or (today - dates[-1]).days > PRICE_INTERVALS[period][1] + 15:
            continue
        latest = items[-1].amount
        earlier = sorted(item.amount for item in items[-7:-1])
        if len(earlier) < 2 or earlier[0] <= ZERO or earlier[-1] / earlier[0] > PRICE_STABLE_SPREAD:
            continue
        before = earlier[len(earlier) // 2]
        if not before * PRICE_MIN_RISE <= latest <= before * PRICE_MAX_RISE or latest - before < 1:
            continue
        rise = latest - before
        yearly = _money(rise * PRICE_INTERVALS[period][2])
        change = (rise / before * 100).quantize(Decimal("0.1"))
        name = _display_name(items)
        insights.append(
            _insight(
                insight_id=f"subscription-increase:{currency}:{key[:60]}:{dates[-1].isoformat()}",
                title=f"{name} costs more than before",
                description=(
                    f"{name} went from {currency} {_money(before):,.2f} to {currency} {_money(latest):,.2f} "
                    f"a {period} (+{change}%), on {dates[-1]:%d %b %Y}. That is about {currency} {yearly:,.2f} "
                    "more a year."
                ),
                insight_type="subscription_price_increase",
                severity="medium",
                supporting_data={
                    "merchant": name,
                    "previous_amount": str(_money(before)),
                    "new_amount": str(_money(latest)),
                    "change_percent": str(change),
                    "billing_period": period,
                    "extra_per_year": str(yearly),
                    "charged_on": dates[-1].isoformat(),
                },
                suggested_action="Check whether the new price is still worth it, or whether a cheaper plan exists.",
                today=today,
                currency=currency,
            )
        )
    return insights
