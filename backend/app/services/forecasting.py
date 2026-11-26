from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialAccount, Transaction
from app.schemas.forecasting import (
    CashFlowForecastPoint,
    CashFlowForecastResponse,
    ForecastHorizon,
)
from app.services.finance import account_transaction_totals, current_account_balance

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
DAILY_HISTORY_DAYS = 365
DAILY_TRAINING_DAYS = 84
DAILY_BASELINE_DAYS = 30
MONTHLY_BASELINE_DAYS = Decimal("30.4375")

HORIZON_MONTHS: dict[ForecastHorizon, int] = {
    "3m": 3,
    "6m": 6,
    "12m": 12,
}

METHOD_LABELS = {
    "weekday_average": "Trailing 12-week weekday averages",
    "daily_moving_average": "30-day moving-average baseline",
    "monthly_average": "Trailing 6-month average",
    "monthly_daily_baseline": "Historical daily average scaled to a month",
}


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _next_month(month_start: date) -> date:
    return date(
        month_start.year + (month_start.month == 12),
        month_start.month % 12 + 1,
        1,
    )


def _month_start(month: date, offset: int) -> date:
    month_index = month.year * 12 + month.month - 1 + offset
    year, zero_based_month = divmod(month_index, 12)
    return date(year, zero_based_month + 1, 1)


def _point(
    *,
    period_start: date,
    period_label: str,
    income: Decimal,
    expenses: Decimal,
    ending_balance: Decimal | None,
) -> CashFlowForecastPoint:
    rounded_income = _money(income)
    rounded_expenses = _money(expenses)
    return CashFlowForecastPoint(
        period_start=period_start,
        period_label=period_label,
        income=rounded_income,
        expenses=rounded_expenses,
        net_cash_flow=_money(rounded_income - rounded_expenses),
        ending_balance=_money(ending_balance) if ending_balance is not None else None,
    )


def _current_balance(
    db: Session, *, user_id: UUID, currency: str
) -> Decimal:
    accounts = list(
        db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.currency == currency,
                FinancialAccount.is_active.is_(True),
            )
        )
    )
    transaction_totals = account_transaction_totals(db, user_id=user_id)
    balance = ZERO
    for account in accounts:
        account_balance = current_account_balance(
            account, transaction_totals.get(account.id, {})
        )
        balance += (
            -account_balance
            if account.account_type == "credit_card"
            else account_balance
        )
    return _money(balance)


def _daily_forecast_rates(
    *,
    daily_totals: dict[date, dict[str, Decimal]],
    today: date,
    data_start: date,
    history_days: int,
    transaction_count: int,
) -> tuple[dict[int, dict[str, Decimal]], str]:
    if history_days >= DAILY_TRAINING_DAYS and transaction_count >= 12:
        training_start = max(data_start, today - timedelta(days=DAILY_TRAINING_DAYS - 1))
        weekday_totals: dict[int, dict[str, Decimal]] = defaultdict(
            lambda: {"income": ZERO, "expense": ZERO}
        )
        weekday_counts: dict[int, int] = defaultdict(int)
        current = training_start
        while current <= today:
            weekday = current.weekday()
            values = daily_totals.get(
                current, {"income": ZERO, "expense": ZERO}
            )
            weekday_totals[weekday]["income"] += values["income"]
            weekday_totals[weekday]["expense"] += values["expense"]
            weekday_counts[weekday] += 1
            current += timedelta(days=1)
        rates = {
            weekday: {
                direction: weekday_totals[weekday][direction]
                / Decimal(weekday_counts[weekday])
                for direction in ("income", "expense")
            }
            for weekday in range(7)
        }
        return rates, "weekday_average"

    baseline_start = today - timedelta(days=DAILY_BASELINE_DAYS - 1)
    totals = {"income": ZERO, "expense": ZERO}
    for offset in range(DAILY_BASELINE_DAYS):
        current = baseline_start + timedelta(days=offset)
        values = daily_totals.get(current, {"income": ZERO, "expense": ZERO})
        totals["income"] += values["income"]
        totals["expense"] += values["expense"]
    average = {
        direction: amount / Decimal(DAILY_BASELINE_DAYS)
        for direction, amount in totals.items()
    }
    return {weekday: average for weekday in range(7)}, "daily_moving_average"


def _monthly_forecast_rates(
    *,
    daily_totals: dict[date, dict[str, Decimal]],
    today: date,
    data_start: date,
    transaction_count: int,
    active_months: int,
) -> tuple[dict[str, Decimal], str]:
    current_month = today.replace(day=1)
    if (
        data_start <= _month_start(current_month, -6)
        and transaction_count >= 30
        and active_months >= 6
    ):
        monthly_totals: list[dict[str, Decimal]] = []
        for offset in range(-6, 0):
            month_start = _month_start(current_month, offset)
            month_end = _month_start(current_month, offset + 1)
            totals = {"income": ZERO, "expense": ZERO}
            current = month_start
            while current < month_end:
                values = daily_totals.get(
                    current, {"income": ZERO, "expense": ZERO}
                )
                totals["income"] += values["income"]
                totals["expense"] += values["expense"]
                current += timedelta(days=1)
            monthly_totals.append(totals)
        return (
            {
                direction: sum(
                    (item[direction] for item in monthly_totals), ZERO
                )
                / Decimal(len(monthly_totals))
                for direction in ("income", "expense")
            },
            "monthly_average",
        )

    history_end = today + timedelta(days=1)
    effective_days = max(DAILY_BASELINE_DAYS, (history_end - data_start).days)
    totals = {"income": ZERO, "expense": ZERO}
    current = data_start
    while current < history_end:
        values = daily_totals.get(current, {"income": ZERO, "expense": ZERO})
        totals["income"] += values["income"]
        totals["expense"] += values["expense"]
        current += timedelta(days=1)
    return (
        {
            direction: amount
            / Decimal(effective_days)
            * MONTHLY_BASELINE_DAYS
            for direction, amount in totals.items()
        },
        "monthly_daily_baseline",
    )


def cash_flow_forecast(
    db: Session,
    *,
    user_id: UUID,
    horizon: ForecastHorizon = "30d",
    currency: str | None = None,
    today: date | None = None,
) -> CashFlowForecastResponse:
    forecast_date = today or datetime.now(timezone.utc).date()
    history_start = forecast_date - timedelta(days=DAILY_HISTORY_DAYS - 1)
    history_start_at = datetime.combine(
        history_start, datetime.min.time(), timezone.utc
    )
    history_end_at = datetime.combine(
        forecast_date + timedelta(days=1), datetime.min.time(), timezone.utc
    )

    accounts = list(
        db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.is_active.is_(True),
            )
        )
    )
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

    rows = list(
        db.execute(
            select(Transaction.occurred_at, Transaction.direction, Transaction.amount)
            .where(
                Transaction.user_id == user_id,
                Transaction.currency == selected_currency,
                Transaction.occurred_at >= history_start_at,
                Transaction.occurred_at < history_end_at,
            )
            .order_by(Transaction.occurred_at.asc())
        )
    )
    daily_totals: dict[date, dict[str, Decimal]] = defaultdict(
        lambda: {"income": ZERO, "expense": ZERO}
    )
    first_transaction_date: date | None = None
    for occurred_at, direction, amount in rows:
        occurred_date = (
            occurred_at.replace(tzinfo=timezone.utc)
            if occurred_at.tzinfo is None
            else occurred_at.astimezone(timezone.utc)
        ).date()
        daily_totals[occurred_date][direction] += Decimal(amount)
        if first_transaction_date is None or occurred_date < first_transaction_date:
            first_transaction_date = occurred_date

    transaction_count = len(rows)
    last_transaction_date = max(daily_totals, default=None)
    active_months = len({day.replace(day=1) for day in daily_totals})
    history_days = (
        (forecast_date - first_transaction_date).days + 1
        if first_transaction_date is not None
        else 0
    )
    balance = _current_balance(
        db, user_id=user_id, currency=selected_currency
    )
    is_daily = horizon == "30d"
    data_start = first_transaction_date or forecast_date

    historical: list[CashFlowForecastPoint] = []
    if first_transaction_date is not None:
        if is_daily:
            display_start = max(
                history_start, forecast_date - timedelta(days=DAILY_BASELINE_DAYS - 1)
            )
            current = max(display_start, first_transaction_date)
            while current <= forecast_date:
                values = daily_totals.get(
                    current, {"income": ZERO, "expense": ZERO}
                )
                historical.append(
                    _point(
                        period_start=current,
                        period_label=f"{current.strftime('%b')} {current.day}",
                        income=values["income"],
                        expenses=values["expense"],
                        ending_balance=None,
                    )
                )
                current += timedelta(days=1)
        else:
            current_month = forecast_date.replace(day=1)
            display_start = max(
                _month_start(current_month, -11),
                first_transaction_date.replace(day=1),
            )
            current = display_start
            while current <= current_month:
                month_end = _next_month(current)
                income = ZERO
                expenses = ZERO
                for occurred_date, values in daily_totals.items():
                    if current <= occurred_date < month_end:
                        income += values["income"]
                        expenses += values["expense"]
                historical.append(
                    _point(
                        period_start=current,
                        period_label=current.strftime("%b %Y"),
                        income=income,
                        expenses=expenses,
                        ending_balance=None,
                    )
                )
                current = month_end

    forecast: list[CashFlowForecastPoint] = []
    running_balance = balance
    if is_daily:
        rates, method = _daily_forecast_rates(
            daily_totals=daily_totals,
            today=forecast_date,
            data_start=data_start,
            history_days=history_days,
            transaction_count=transaction_count,
        )
        rounded_totals = {"income": ZERO, "expense": ZERO}
        raw_totals = {"income": ZERO, "expense": ZERO}
        for offset in range(1, 31):
            period = forecast_date + timedelta(days=offset)
            rate = rates[period.weekday()]
            period_amounts: dict[str, Decimal] = {}
            for direction in ("income", "expense"):
                raw_totals[direction] += rate[direction]
                rounded_total = _money(raw_totals[direction])
                period_amounts[direction] = rounded_total - rounded_totals[direction]
                rounded_totals[direction] = rounded_total
            point = _point(
                period_start=period,
                period_label=f"{period.strftime('%b')} {period.day}",
                income=period_amounts["income"],
                expenses=period_amounts["expense"],
                ending_balance=running_balance
                + period_amounts["income"]
                - period_amounts["expense"],
            )
            running_balance = point.ending_balance or ZERO
            forecast.append(point)
        sufficient = (
            history_days >= 90
            and transaction_count >= 30
            and active_months >= 3
            and last_transaction_date is not None
            and (forecast_date - last_transaction_date).days <= 45
        )
    else:
        rates, method = _monthly_forecast_rates(
            daily_totals=daily_totals,
            today=forecast_date,
            data_start=data_start,
            transaction_count=transaction_count,
            active_months=active_months,
        )
        rounded_totals = {"income": ZERO, "expense": ZERO}
        raw_totals = {"income": ZERO, "expense": ZERO}
        for offset in range(HORIZON_MONTHS[horizon]):
            period = _month_start(forecast_date.replace(day=1), offset + 1)
            period_amounts: dict[str, Decimal] = {}
            for direction in ("income", "expense"):
                raw_totals[direction] += rates[direction]
                rounded_total = _money(raw_totals[direction])
                period_amounts[direction] = rounded_total - rounded_totals[direction]
                rounded_totals[direction] = rounded_total
            point = _point(
                period_start=period,
                period_label=period.strftime("%b %Y"),
                income=period_amounts["income"],
                expenses=period_amounts["expense"],
                ending_balance=running_balance
                + period_amounts["income"]
                - period_amounts["expense"],
            )
            running_balance = point.ending_balance or ZERO
            forecast.append(point)
        sufficient = (
            data_start <= _month_start(forecast_date.replace(day=1), -6)
            and transaction_count >= 30
            and active_months >= 6
            and last_transaction_date is not None
            and (forecast_date - last_transaction_date).days <= 90
        )

    expected_income = _money(sum((item.income for item in forecast), ZERO))
    expected_expenses = _money(sum((item.expenses for item in forecast), ZERO))
    expected_net = _money(expected_income - expected_expenses)
    method_label = METHOD_LABELS[method]
    if sufficient:
        sufficiency = "adequate"
        warning = None
        explanation = (
            f"Forecasts use {method_label.lower()} from your {history_days} days "
            f"of recorded history. This is a baseline estimate, not a guarantee."
        )
    else:
        sufficiency = "limited"
        warning = (
            "Limited history: this is a simple baseline. Forecasts can improve "
            "as you record more transactions."
        )
        explanation = (
            f"Using {method_label.lower()} because only {history_days} days and "
            f"{transaction_count} transactions are available in the last year. "
            "No historical values have been fabricated; this baseline is not a "
            "reliability or accuracy claim."
        )

    return CashFlowForecastResponse(
        currency=selected_currency,
        available_currencies=currencies,
        horizon=horizon,
        granularity="day" if is_daily else "month",
        method=method,
        method_label=method_label,
        explanation=explanation,
        data_sufficiency=sufficiency,
        data_sufficiency_warning=warning,
        history_days=history_days,
        transaction_count=transaction_count,
        historical=historical,
        forecast=forecast,
        current_balance=balance,
        expected_income=expected_income,
        expected_expenses=expected_expenses,
        expected_net_cash_flow=expected_net,
        projected_ending_balance=_money(balance + expected_net),
    )
