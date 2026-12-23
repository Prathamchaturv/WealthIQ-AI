"""Turn a simulation into the Twin API response: percentiles, monthly risk, drivers, summary."""

from collections import defaultdict
from datetime import timedelta
from statistics import pstdev

import numpy as np

from app.schemas.twin import (
    Assumptions,
    BalancePercentiles,
    DailyBalance,
    DataStatus,
    FixedEvent,
    IncomeStreamOut,
    MonthlyOutlook,
    RiskDriver,
    SimulationResponse,
)
from app.services.twin.history import TwinHistory, from_minor
from app.services.twin.simulation import (
    RISK_PROBABILITY,
    Simulation,
    earliest_risk_day,
    shortfall_probability,
)


def money_text(currency: str, minor: int | float) -> str:
    return f"{currency} {from_minor(minor):,.0f}"


def percent_text(probability: float) -> str:
    if probability <= 0:
        return "0%"
    if probability < 0.01:
        return "under 1%"
    whole = round(probability * 100)
    if whole in (5, 10) and abs(probability * 100 - whole) >= 0.05:
        # Next to the 5% and 10% limits, a rounded "5%" could read as inside the limit when it is not.
        return f"{probability * 100:.1f}%"
    return f"{whole}%"


def data_status(history: TwinHistory) -> DataStatus:
    days, count = history.history_days, history.transaction_count
    messages = {
        "none": "No transactions yet. Add or import at least 3 weeks of transactions to see your Twin.",
        "too_little": (
            f"Only {days} days and {count} transactions are recorded. The Twin needs at least "
            "3 weeks and 10 transactions before it can simulate anything."
        ),
        "thin": (
            f"Less than 2 months of history ({days} days), so the ranges are deliberately wide. "
            "They will narrow as you record more."
        ),
        "limited": (
            f"{days} days of history: yearly costs and festival spending are not visible yet, "
            "so treat months far ahead with care."
        ),
        "adequate": None,
    }
    message = messages[history.quality]
    mostly_demo = history.demo_share > 0.5
    if mostly_demo:
        demo = "Most of this history is demo or sandbox data (generated, not real transactions), so these results describe that data, not you."
        message = f"{message} {demo}" if message else demo
    return DataStatus(
        quality=history.quality,
        history_days=days,
        transaction_count=count,
        message=message,
        is_mostly_demo_data=mostly_demo,
    )


def _percentiles(values: np.ndarray) -> BalancePercentiles:
    low, median, high = np.percentile(values, (10, 50, 90))
    return BalancePercentiles(low=from_minor(low), median=from_minor(median), high=from_minor(high))


def _category_swings(history: TwinHistory) -> list[tuple[str, float, int, int]]:
    if history.first_date is None:
        return []
    month_keys = [
        ((history.first_date + timedelta(days=index)).year, (history.first_date + timedelta(days=index)).month)
        for index in range(history.history_days)
    ]
    full_months = sorted(set(month_keys))[1:-1] or sorted(set(month_keys))
    swings = []
    for name, series in history.spend_by_category.items():
        totals: dict[tuple[int, int], int] = defaultdict(int)
        for key, amount in zip(month_keys, series.tolist()):
            totals[key] += amount
        monthly = [totals[key] for key in full_months]
        if len(monthly) >= 2 and max(monthly) > 0:
            swings.append((name, pstdev(monthly), min(monthly), max(monthly)))
    return sorted(swings, key=lambda item: -item[1])


def risk_drivers(simulation: Simulation) -> list[RiskDriver]:
    history = simulation.history
    currency = history.currency
    slices = simulation.month_slices()
    drivers: list[tuple[float, RiskDriver]] = []

    nets = []
    previous = np.full(simulation.paths, history.balance)
    for _, part in slices:
        end = simulation.balances[:, part.stop - 1]
        nets.append(float(np.median(end - previous)))
        previous = end
    typical_net = sum(nets) / len(nets) if nets else 0.0
    if typical_net < 0:
        drivers.append(
            (
                -typical_net,
                RiskDriver(
                    kind="deficit",
                    label="Spending is higher than income",
                    detail=f"In a typical month your balance falls by about {money_text(currency, -typical_net)}.",
                    amount=from_minor(-typical_net),
                ),
            )
        )

    irregular = np.stack([simulation.irregular_income[:, part].sum(axis=1) for _, part in slices])
    if irregular.mean() > 0:
        low, high = np.percentile(irregular, (10, 90))
        if high > 0:
            drivers.append(
                (
                    (high - low) / 2,
                    RiskDriver(
                        kind="irregular_income",
                        label="Irregular income varies a lot",
                        detail=(
                            f"Income that does not arrive on a fixed schedule ranged from "
                            f"{money_text(currency, low)} to {money_text(currency, high)} in a typical simulated month."
                        ),
                        amount=from_minor((high - low) / 2),
                    ),
                )
            )

    monthly_spend = float(np.median([simulation.spend[:, part].sum(axis=1).mean() for _, part in slices])) if slices else 0.0
    bills = sorted(
        (event for event in simulation.fixed_events if event[3] == "bill" and event[0] < simulation.report_days),
        key=lambda event: event[1],
    )
    if bills and -bills[0][1] >= 0.15 * max(monthly_spend, 1):
        index, amount, label, _ = bills[0]
        drivers.append(
            (
                -amount,
                RiskDriver(
                    kind="bill",
                    label=f"Large bill: {label}",
                    detail=f"{money_text(currency, -amount)} due on {simulation.day(index).strftime('%d %b %Y')}.",
                    amount=from_minor(-amount),
                ),
            )
        )

    for name, swing, low, high in _category_swings(history)[:2]:
        drivers.append(
            (
                swing,
                RiskDriver(
                    kind="category",
                    label=f"{name} spending swings",
                    detail=f"It ranged from {money_text(currency, low)} to {money_text(currency, high)} a month in your history.",
                    amount=from_minor(swing),
                ),
            )
        )

    if history.goal_monthly_total > 0:
        drivers.append(
            (
                history.goal_monthly_total,
                RiskDriver(
                    kind="goals",
                    label="Money set aside for goals",
                    detail=f"Your plan sets aside {money_text(currency, history.goal_monthly_total)} a month for savings goals.",
                    amount=from_minor(history.goal_monthly_total),
                ),
            )
        )
    drivers.sort(key=lambda item: -item[0])
    return [driver for _, driver in drivers[:4]]


def _summary(probability: float, risk_date, drivers: list[RiskDriver], months: int) -> str:
    if probability < 0.02:
        return (
            f"Your balance is very likely to stay above zero for the next {months} months "
            f"(shortfall chance {percent_text(probability)})."
        )
    reason = f", mainly because of: {drivers[0].label.lower()}" if drivers else ""
    if risk_date is not None:
        return (
            f"There is a {percent_text(probability)} chance your balance drops below zero in the next "
            f"{months} months. The risk passes {round(RISK_PROBABILITY * 100)}% around "
            f"{risk_date.strftime('%d %b %Y')}{reason}."
        )
    return (
        f"There is a {percent_text(probability)} chance your balance drops below zero at some point "
        f"in the next {months} months, though it never reaches {round(RISK_PROBABILITY * 100)}% on any single day{reason}."
    )


def _stream_out(stream) -> IncomeStreamOut:
    return IncomeStreamOut(
        name=stream.name,
        day_of_month=stream.day_of_month,
        typical_amount=from_minor(float(np.median(stream.amounts))),
        next_date=stream.next_date,
    )


def simulation_response(
    simulation: Simulation | None, history: TwinHistory, *, currencies: list[str], months: int
) -> SimulationResponse:
    status = data_status(history)
    if simulation is None:
        return SimulationResponse(
            currency=history.currency,
            available_currencies=currencies,
            data=status,
            starting_balance=from_minor(history.balance),
            horizon_months=months,
            summary=status.message or "Not enough history to simulate.",
            shortfall_probability=None,
            earliest_risk_date=None,
            daily=[],
            monthly=[],
            drivers=[],
            upcoming_fixed_events=[],
            assumptions=None,
        )

    report = simulation.balances[:, : simulation.report_days]
    low, median, high = np.percentile(report, (10, 50, 90), axis=0)
    daily = [
        DailyBalance(date=simulation.day(index), low=from_minor(low[index]), median=from_minor(median[index]), high=from_minor(high[index]))
        for index in range(simulation.report_days)
    ]
    monthly = []
    for first, part in simulation.month_slices():
        window = simulation.balances[:, part]
        monthly.append(
            MonthlyOutlook(
                month=first,
                label=first.strftime("%b %Y"),
                end_balance=_percentiles(window[:, -1]),
                lowest_balance=_percentiles(window.min(axis=1)),
                shortfall_probability=round(float((window.min(axis=1) < 0).mean()), 4),
                median_income=from_minor(np.median(simulation.income[:, part].sum(axis=1))),
                median_spending=from_minor(np.median(simulation.spend[:, part].sum(axis=1))),
                fixed_outflows=from_minor(-simulation.fixed[part].sum()),
            )
        )
    probability = shortfall_probability(report)
    risk_index = earliest_risk_day(simulation)
    risk_date = simulation.day(risk_index) if risk_index is not None else None
    drivers = risk_drivers(simulation)
    events = [
        FixedEvent(date=simulation.day(index), label=label, kind=kind, amount=from_minor(-amount))
        for index, amount, label, kind in sorted(simulation.fixed_events)
        if index < min(simulation.report_days, 90)
    ][:12]
    notes = [
        "Day-to-day spending and irregular income are replayed from random weeks of your own history.",
        "Tracked recurring bills, regular monthly payments found in your history (such as rent or an EMI) and planned goal contributions are fixed events; their past payments are left out of the replay so they are not counted twice.",
        "Planned goal contributions are treated as money set aside, even though the contribution ledger does not move money.",
        "Transfers between your own accounts are left out.",
    ]
    if history.quality == "thin":
        notes.append("History is short, so each simulated future also gets a wide random overall level of spending and income.")
    return SimulationResponse(
        currency=history.currency,
        available_currencies=currencies,
        data=status,
        starting_balance=from_minor(history.balance),
        horizon_months=months,
        summary=_summary(probability, risk_date, drivers, months),
        shortfall_probability=round(probability, 4),
        earliest_risk_date=risk_date,
        daily=daily,
        monthly=monthly,
        drivers=drivers,
        upcoming_fixed_events=events,
        assumptions=Assumptions(
            paths=simulation.paths,
            seed=simulation.seed,
            regular_income=[_stream_out(stream) for stream in history.streams],
            regular_payments=[_stream_out(stream) for stream in history.expense_streams],
            recurring_bills=len(history.bills),
            bill_payments_removed_from_history=history.matched_bill_payments,
            goal_contributions_per_month=from_minor(history.goal_monthly_total),
            transfers_excluded=history.transfers_excluded,
            notes=notes,
        ),
    )
