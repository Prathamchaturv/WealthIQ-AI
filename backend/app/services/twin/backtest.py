"""Rolling backtest of the cash-flow forecast methods on the user's own history.

For each window start ("origin") the methods see only the history up to that day and
predict the next 30 days of income and spending. Errors are measured against what
actually happened, in the user's currency:
- net_30d: absolute error of the 30-day net cash flow;
- balance_path: mean absolute error of the running balance change over those 30 days.
"""

import logging
import warnings
from collections import OrderedDict, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.schemas.twin import BacktestMethod, BacktestResponse
from app.services.finance import ensure_utc
from app.services.forecasting import _daily_forecast_rates
from app.services.twin.history import load_history
from app.services.twin.report import data_status

ZERO = Decimal("0")
CENT = Decimal("0.01")
WINDOW_DAYS = 30
MIN_TRAINING_DAYS = 60
ORIGIN_STEP_DAYS = 14
MAX_WINDOWS = 8
MIN_WINDOWS = 3
_CACHE: "OrderedDict[tuple, BacktestResponse]" = OrderedDict()
_CACHE_SIZE = 64

Daily = dict[date, dict[str, Decimal]]


def _prophet_status() -> tuple[bool, str | None]:
    try:
        import prophet  # noqa: F401
    except Exception:  # missing, or a broken CmdStan install
        return False, "The optional Prophet library is not installed (see backend/requirements-prophet.txt)."
    return True, None


def _baseline(daily: Daily, origin: date, first: date, count: int) -> list[tuple[Decimal, Decimal]]:
    rates, _ = _daily_forecast_rates(
        daily_totals=daily,
        today=origin,
        data_start=first,
        history_days=(origin - first).days + 1,
        transaction_count=count,
    )
    days = [origin + timedelta(days=offset) for offset in range(1, WINDOW_DAYS + 1)]
    return [(rates[day.weekday()]["income"], rates[day.weekday()]["expense"]) for day in days]


def _seasonal(daily: Daily, origin: date, first: date) -> list[tuple[Decimal, Decimal]]:
    """Day-of-month seasonal average: salaries, rent and EMIs repeat on the same date each month."""
    cycles = min(3, max(1, (origin - first).days // 30))
    predictions = []
    for offset in range(1, WINDOW_DAYS + 1):
        day = origin + timedelta(days=offset)
        totals = {"income": ZERO, "expense": ZERO}
        for back in range(1, cycles + 1):
            past = day - timedelta(days=round(30.4375 * back))
            values = daily.get(past)
            if values:
                totals["income"] += values["income"]
                totals["expense"] += values["expense"]
        predictions.append((totals["income"] / cycles, totals["expense"] / cycles))
    return predictions


def _prophet(daily: Daily, origin: date, first: date) -> list[tuple[Decimal, Decimal]]:
    import pandas as pd
    from prophet import Prophet

    logging.getLogger("cmdstanpy").disabled = True
    start = max(first, origin - timedelta(days=364))
    dates = [start + timedelta(days=offset) for offset in range((origin - start).days + 1)]
    result: dict[str, list[Decimal]] = {}
    for direction in ("income", "expense"):
        frame = pd.DataFrame(
            {
                "ds": pd.to_datetime(dates),
                "y": [float(daily.get(day, {}).get(direction, ZERO)) for day in dates],
            }
        )
        # Flat trend: a linear trend fitted to a few months of spiky daily cash flow drifts badly.
        model = Prophet(growth="flat", weekly_seasonality=True, yearly_seasonality=False, daily_seasonality=False)
        model.add_seasonality(name="monthly", period=30.4375, fourier_order=5)
        with warnings.catch_warnings():
            # Prophet's own pandas calls raise deprecation warnings under pandas 3+.
            warnings.simplefilter("ignore")
            model.fit(frame)
            future = model.make_future_dataframe(periods=WINDOW_DAYS, include_history=False)
            # Not clipped at zero: the seasonal waves that smooth a payday spike dip below
            # zero on other days, and clipping those would inflate the 30-day totals.
            values = model.predict(future)["yhat"].tolist()
        result[direction] = [Decimal(str(round(value, 2))) for value in values]
    return list(zip(result["income"], result["expense"]))


def _errors(predicted: list[tuple[Decimal, Decimal]], actual: list[tuple[Decimal, Decimal]]) -> tuple[Decimal, Decimal]:
    running_predicted = running_actual = ZERO
    path_error = ZERO
    for (p_income, p_expense), (a_income, a_expense) in zip(predicted, actual):
        running_predicted += p_income - p_expense
        running_actual += a_income - a_expense
        path_error += abs(running_predicted - running_actual)
    return abs(running_predicted - running_actual), path_error / len(actual)


def run_backtest(
    db: Session, *, user_id: UUID, currency: str, today: date | None = None
) -> BacktestResponse:
    today = today or datetime.now(timezone.utc).date()
    fingerprint = db.execute(
        select(func.count(), func.max(Transaction.created_at), func.sum(Transaction.amount)).where(
            Transaction.user_id == user_id, Transaction.currency == currency
        )
    ).one()
    key = (user_id, currency, today, tuple(fingerprint))
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]

    status = data_status(load_history(db, user_id=user_id, currency=currency, today=today))
    rows = db.execute(
        select(Transaction.occurred_at, Transaction.direction, Transaction.amount).where(
            Transaction.user_id == user_id,
            Transaction.currency == currency,
            Transaction.occurred_at < datetime.combine(today + timedelta(days=1), datetime.min.time(), timezone.utc),
        )
    ).all()
    daily: Daily = defaultdict(lambda: {"income": ZERO, "expense": ZERO})
    for occurred_at, direction, amount in rows:
        daily[ensure_utc(occurred_at).date()][direction] += Decimal(amount)
    first = min(daily, default=today)

    origins = []
    origin = today - timedelta(days=WINDOW_DAYS)
    while (origin - first).days + 1 >= MIN_TRAINING_DAYS and len(origins) < MAX_WINDOWS:
        origins.append(origin)
        origin -= timedelta(days=ORIGIN_STEP_DAYS)

    prophet_available, prophet_reason = _prophet_status()
    methods = {
        "baseline": ("Current baseline", "The app's existing forecast: weekday averages, or a 30-day moving average when history is short."),
        "seasonal": ("Day-of-month seasonal", "Average of the same date in the previous 3 months, so monthly salary, rent and EMIs line up."),
        "prophet": ("Prophet", "The Prophet library (flat trend, weekly and monthly seasonality), fitted separately to income and spending."),
    }
    errors: dict[str, list[tuple[Decimal, Decimal]]] = {name: [] for name in methods}
    monthly_spend: list[Decimal] = []
    for origin in origins:
        trained = {day: values for day, values in daily.items() if day <= origin}
        count = sum(1 for occurred_at, _, _ in rows if ensure_utc(occurred_at).date() <= origin)
        actual = [
            (daily.get(day, {}).get("income", ZERO), daily.get(day, {}).get("expense", ZERO))
            for day in (origin + timedelta(days=offset) for offset in range(1, WINDOW_DAYS + 1))
        ]
        monthly_spend.append(sum((spent for _, spent in actual), ZERO))
        errors["baseline"].append(_errors(_baseline(trained, origin, first, count), actual))
        errors["seasonal"].append(_errors(_seasonal(trained, origin, first), actual))
        if prophet_available:
            errors["prophet"].append(_errors(_prophet(trained, origin, first), actual))

    scale = sum(monthly_spend, ZERO) / len(monthly_spend) if monthly_spend else ZERO
    results = []
    for name, (label, description) in methods.items():
        found = errors[name]
        available = name != "prophet" or prophet_available
        net = sum((item[0] for item in found), ZERO) / len(found) if found else None
        path = sum((item[1] for item in found), ZERO) / len(found) if found else None
        results.append(
            BacktestMethod(
                key=name,
                label=label,
                description=description,
                available=available,
                unavailable_reason=None if available else prophet_reason,
                net_30d_mae=net.quantize(CENT) if net is not None else None,
                balance_path_mae=path.quantize(CENT) if path is not None else None,
                scaled_net_error=round(float(net / scale), 4) if net is not None and scale > 0 else None,
                windows=len(found),
            )
        )

    enough = len(origins) >= MIN_WINDOWS
    best = None
    if enough:
        scored = sorted((item for item in results if item.balance_path_mae is not None), key=lambda item: item.balance_path_mae)
        # Only name a winner when it is clearly ahead (more than 10% lower error).
        if len(scored) >= 2 and scored[0].balance_path_mae < scored[1].balance_path_mae * Decimal("0.9"):
            best = scored[0].key
    needed = MIN_TRAINING_DAYS + WINDOW_DAYS + ORIGIN_STEP_DAYS * (MIN_WINDOWS - 1)
    if not origins:
        message = (
            f"Not enough history to backtest: it needs at least {MIN_TRAINING_DAYS + WINDOW_DAYS} days "
            f"(you have {status.history_days}). No accuracy can be claimed yet."
        )
    elif not enough:
        message = (
            f"Only {len(origins)} test window{'s' if len(origins) != 1 else ''} fit in your history; at least "
            f"{MIN_WINDOWS} are needed (about {needed} days) before the methods can be compared fairly."
        )
    else:
        message = f"Each method was tested on {len(origins)} past 30-day windows it had not seen."
    if status.is_mostly_demo_data:
        message += " Most of this history is generated demo or sandbox data, so these errors say nothing about real-world accuracy."
    response = BacktestResponse(
        currency=currency,
        data=status,
        windows=len(origins),
        window_days=WINDOW_DAYS,
        enough_data=enough,
        message=message,
        best_method=best,
        methods=results,
    )
    _CACHE[key] = response
    if len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return response
