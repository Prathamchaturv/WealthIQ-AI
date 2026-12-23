"""'Can I afford this?' and 'Safe to spend today', answered on the simulated futures.

A purchase is applied to the same simulated futures as the baseline (common random
numbers), so the difference in risk is caused by the purchase alone.
"""

from datetime import date
from decimal import ROUND_CEILING, Decimal

import numpy as np

from app.schemas.twin import (
    AffordRequest,
    AffordResponse,
    GoalEffect,
    InstallmentOption,
    SafeToSpendResponse,
)
from app.services.twin.history import TwinHistory, add_months, from_minor, to_minor
from app.services.twin.report import data_status, money_text, percent_text
from app.services.twin.simulation import Simulation

RISK_LIMIT = 0.05
RISK_WINDOW_DAYS = 90
INSTALLMENT_MONTHS = (3, 6, 12)
NO_INCOME_WINDOW_DAYS = 30


def _with_today(simulation: Simulation) -> np.ndarray:
    """Balances indexed from today (column 0 is today's balance)."""
    start = np.full((simulation.paths, 1), simulation.history.balance, dtype=np.int64)
    return np.hstack([start, simulation.balances])


def _risk(full: np.ndarray, first: int, payments: list[tuple[int, int]], window_days: int) -> float:
    last = min(full.shape[1], first + window_days + 1)
    window = full[:, first:last]
    if payments:
        paid = np.zeros(window.shape[1], dtype=np.int64)
        for offset, amount in payments:
            if offset < len(paid):
                paid[offset:] += amount
        window = window - paid[None, :]
    return float((window.min(axis=1) < 0).mean())


def max_spend_today(simulation: Simulation, window_days: int = RISK_WINDOW_DAYS) -> int:
    """The largest one-off amount (minor units) that could leave the account today while the chance
    of going below zero within window_days stays at RISK_LIMIT or less: the "yes" line of afford()."""
    lowest = _with_today(simulation)[:, : window_days + 1].min(axis=1)
    return max(0, int(np.floor(np.percentile(lowest, RISK_LIMIT * 100))))


def _installment_payments(amount: int, months: int, purchase: date) -> list[tuple[int, int]]:
    base, remainder = divmod(amount, months)
    return [
        ((add_months(purchase, index) - purchase).days, base + (remainder if index == 0 else 0))
        for index in range(months)
    ]


def afford(
    simulation: Simulation | None, history: TwinHistory, request: AffordRequest
) -> AffordResponse:
    purchase = request.date or history.today
    amount = to_minor(request.amount)
    currency = history.currency
    status = data_status(history)
    common = {
        "currency": currency,
        "item_name": request.item_name,
        "amount": request.amount,
        "purchase_date": purchase,
        "risk_limit": RISK_LIMIT,
        "risk_window_days": RISK_WINDOW_DAYS,
        "data": status,
    }
    if simulation is None:
        return AffordResponse(
            **common,
            verdict="unknown",
            headline="Not enough history to answer yet",
            explanation=[status.message or "Record more transactions first."],
            shortfall_probability=None,
            shortfall_probability_without=None,
            earliest_safe_date=None,
            installments=[],
            goal_effects=[],
            goal_note=None,
            before_after=[],
        )

    full = _with_today(simulation)
    first = (purchase - history.today).days
    risk_now = _risk(full, first, [(0, amount)], RISK_WINDOW_DAYS)
    risk_without = _risk(full, first, [], RISK_WINDOW_DAYS)

    safe_date: date | None = purchase if risk_now <= RISK_LIMIT else None
    safe_risk = risk_now
    if safe_date is None:
        for candidate in range(first + 7, simulation.report_days + 1, 7):
            candidate_risk = _risk(full, candidate, [(0, amount)], RISK_WINDOW_DAYS)
            if candidate_risk <= RISK_LIMIT:
                safe_date = simulation.day(candidate - 1)
                safe_risk = candidate_risk
                break
    verdict = "yes" if safe_date == purchase else "wait" if safe_date else "no"

    installments = []
    for months in INSTALLMENT_MONTHS:
        payments = _installment_payments(amount, months, purchase)
        window = max(RISK_WINDOW_DAYS, payments[-1][0] + 30)
        risk = _risk(full, first, payments, window)
        installments.append(
            InstallmentOption(
                months=months,
                monthly_amount=from_minor(payments[-1][1]),
                shortfall_probability=round(risk, 4),
                within_risk_limit=risk <= RISK_LIMIT,
            )
        )

    goal_effects: list[GoalEffect] = []
    goal_note = None
    total = history.goal_monthly_total
    if total > 0:
        pause = int((Decimal(amount) / Decimal(total)).to_integral_value(ROUND_CEILING))
        for goal in history.goals:
            before = goal.eta(history.today)
            after = goal.eta(history.today, pause) if goal.monthly > 0 else before
            goal_effects.append(
                GoalEffect(
                    goal_id=str(goal.goal_id),
                    name=goal.name,
                    date_before=before,
                    date_after=after,
                    delay_months=pause if goal.monthly > 0 else 0,
                    monthly_contribution=from_minor(goal.monthly),
                )
            )
        goal_note = (
            f"If you paused goal saving to pay for it, your goals would move back about "
            f"{pause} month{'s' if pause != 1 else ''}."
        )
    elif history.goals:
        goal_note = (
            "Your goals have no planned monthly contribution, so their dates do not change, "
            f"but you would have {money_text(currency, amount)} less to put towards them."
        )

    item = request.item_name
    when = purchase.strftime("%d %b %Y")
    headline = {
        "yes": f"Yes, you can afford {item} on {when}.",
        "wait": f"Wait: {item} is safer from {safe_date.strftime('%d %b %Y') if safe_date else ''}.",
        "no": f"No: {item} would put you at real risk of running short.",
    }[verdict]
    explanation = [
        f"Buying it on {when} gives a {percent_text(risk_now)} chance of your balance going below zero "
        f"in the next {RISK_WINDOW_DAYS} days (without it: {percent_text(risk_without)}).",
        f"The answer is yes only when that chance is {round(RISK_LIMIT * 100)}% or less.",
    ]
    if verdict == "wait" and safe_date:
        explanation.append(f"If you wait until {safe_date.strftime('%d %b %Y')}, the chance falls to {percent_text(safe_risk)}.")
    if risk_without > RISK_LIMIT:
        explanation.append(
            f"Even without this purchase the chance is {percent_text(risk_without)}, so your regular "
            "cash flow is the bigger issue."
        )
    if verdict != "yes":
        option = next((choice for choice in installments if choice.within_risk_limit), None)
        if option:
            explanation.append(
                f"Paying in {option.months} monthly installments of {currency} {option.monthly_amount:,.0f} "
                f"keeps the chance at {percent_text(option.shortfall_probability)} (before any interest or fees)."
            )
    if status.message:
        explanation.append(status.message)

    report = full[:, : simulation.report_days + 1]
    after = report.copy()
    after[:, first:] -= amount
    points = [0] + [part.stop for _, part in simulation.month_slices()]
    before_after = [
        {
            "date": history.today if index == 0 else simulation.day(index - 1),
            "without": from_minor(np.median(report[:, index])),
            "with_purchase": from_minor(np.median(after[:, index])),
        }
        for index in points
        if index < report.shape[1]
    ]
    return AffordResponse(
        **common,
        verdict=verdict,
        headline=headline,
        explanation=explanation,
        shortfall_probability=round(risk_now, 4),
        shortfall_probability_without=round(risk_without, 4),
        earliest_safe_date=safe_date,
        installments=installments,
        goal_effects=goal_effects,
        goal_note=goal_note,
        before_after=before_after,
    )


def safe_to_spend(simulation: Simulation | None, history: TwinHistory) -> SafeToSpendResponse:
    status = data_status(history)
    stream = min(history.streams, key=lambda item: item.next_date, default=None)
    next_income = stream.next_date if stream else None
    window = max(1, (next_income - history.today).days - 1) if next_income else NO_INCOME_WINDOW_DAYS
    common = {
        "currency": history.currency,
        "next_income_date": next_income,
        "next_income_source": stream.name if stream else None,
        "window_days": window,
        "risk_limit": RISK_LIMIT,
        "data": status,
    }
    if simulation is None:
        return SafeToSpendResponse(
            **common,
            amount=None,
            shortfall_probability_without=None,
            explanation=status.message or "Not enough history yet.",
        )
    lowest = _with_today(simulation)[:, : window + 1].min(axis=1)
    risk_without = float((lowest < 0).mean())
    allowance = int(np.floor(np.percentile(lowest, RISK_LIMIT * 100)))
    allowance = max(0, allowance // 100 * 100)  # whole currency units
    until = (
        f"before {stream.name} on {next_income.strftime('%d %b %Y')}"
        if stream and next_income
        else f"in the next {NO_INCOME_WINDOW_DAYS} days (no regular income was found to wait for)"
    )
    if allowance > 0:
        explanation = (
            f"You can spend up to {money_text(history.currency, allowance)} today, on top of your usual "
            f"spending, and keep the chance of running short {until} under {round(RISK_LIMIT * 100)}%."
        )
    else:
        explanation = (
            f"Spending anything extra today is risky: even without it there is a "
            f"{percent_text(risk_without)} chance of running short {until}."
        )
    return SafeToSpendResponse(
        **common,
        amount=from_minor(allowance),
        shortfall_probability_without=round(risk_without, 4),
        explanation=explanation,
    )
