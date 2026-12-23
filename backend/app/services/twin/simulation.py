"""Monte Carlo cash-flow simulation for the WealthIQ Twin.

Each simulated future is built from the user's own history:
- regular income (salary-like streams) on its usual day, with an amount drawn from past credits;
- irregular income and day-to-day spending replayed from random 7-day blocks of history,
  so lumpy freelance payments and big spending weeks happen as often as they did before;
- tracked recurring bills and planned goal contributions as fixed events;
- a per-future overall level for spending and irregular income, wider when history is short,
  so a thin history shows honestly wide ranges.
Balances are integer minor units throughout.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from app.services.planning import advance_due_date
from app.services.twin.history import LEVEL_SIGMA, TwinHistory, add_months

PATHS = 1000
RISK_PROBABILITY = 0.10
# Shortfall alerts and the surplus check look this far ahead.
ALERT_HORIZON_DAYS = 60  # "meaningful" shortfall risk for the earliest-risk date
EXTRA_DAYS = 90  # simulated past the reported horizon so late purchases get a full risk window
PERCENTILES = (10, 50, 90)


@dataclass
class Simulation:
    history: TwinHistory
    start: date  # day index 0 (tomorrow)
    report_days: int
    months: int
    paths: int
    seed: int
    balances: np.ndarray  # (paths, days) end-of-day balance
    income: np.ndarray  # (paths, days)
    spend: np.ndarray  # (paths, days) day-to-day spending
    irregular_income: np.ndarray  # (paths, days)
    fixed: np.ndarray  # (days,) bills and goal contributions, negative
    fixed_events: list[tuple[int, int, str, str]]  # (day index, amount, label, kind)

    def day(self, index: int) -> date:
        return self.start + timedelta(days=index)

    def index(self, day: date) -> int:
        return (day - self.start).days

    def month_slices(self) -> list[tuple[date, slice]]:
        slices = []
        month_start = self.start.replace(day=1)
        for offset in range(self.months + 1):
            first = add_months(month_start, offset, 1)
            following = add_months(month_start, offset + 1, 1)
            lo = max(0, self.index(first))
            hi = min(self.report_days, self.index(following))
            if hi > lo:
                slices.append((first, slice(lo, hi)))
        return slices[: self.months]


def _block_bootstrap(rng: np.random.Generator, series: np.ndarray, paths: int, days: int) -> np.ndarray:
    if len(series) < 7:
        series = np.resize(series, 7) if len(series) else np.zeros(7, dtype=np.int64)
    weeks = -(-days // 7)
    starts = rng.integers(0, len(series) - 6, size=(paths, weeks))
    index = (starts[:, :, None] + np.arange(7)).reshape(paths, weeks * 7)[:, :days]
    return series[index]


def _scale(values: np.ndarray, factors: np.ndarray) -> np.ndarray:
    return np.rint(values * factors[:, None]).astype(np.int64)


def _fixed_events(history: TwinHistory, start: date, days: int) -> list[tuple[int, int, str, str]]:
    end = start + timedelta(days=days - 1)
    events: list[tuple[int, int, str, str]] = []
    for bill in history.bills:
        due = bill.due_date
        while due <= end:
            index = max(0, (due - start).days)  # an overdue bill is assumed paid tomorrow
            events.append((index, -bill.amount, bill.name, "bill"))
            due = advance_due_date(due, bill.frequency, due)
    for stream in history.expense_streams:
        due = stream.next_date
        amount = int(np.median(stream.amounts))
        while due <= end:
            events.append(((due - start).days, -amount, f"{stream.name} (regular payment)", "bill"))
            due = add_months(due, 1, stream.day_of_month)
    for goal in history.goals:
        left = goal.remaining
        month = add_months(start, 1, 1) if start.day != 1 else start
        while goal.monthly > 0 and left > 0 and month <= end:
            amount = min(goal.monthly, left)
            events.append(((month - start).days, -amount, goal.name, "goal"))
            left -= amount
            month = add_months(month, 1, 1)
    return events


def run_simulation(
    history: TwinHistory, *, months: int = 12, paths: int = PATHS, seed: int = 0
) -> Simulation:
    if history.quality in ("none", "too_little"):
        raise ValueError("Not enough history to simulate.")
    rng = np.random.default_rng(seed)
    start = history.today + timedelta(days=1)
    report_days = (add_months(history.today, months) - history.today).days
    days = report_days + EXTRA_DAYS
    sigma = LEVEL_SIGMA[history.quality]

    spend_level = np.exp(rng.normal(0.0, sigma, size=paths))
    income_level = np.exp(rng.normal(0.0, sigma, size=paths))
    spend = _scale(_block_bootstrap(rng, history.spend_daily, paths, days), spend_level)
    irregular = _scale(_block_bootstrap(rng, history.irregular_income_daily, paths, days), income_level)

    income = irregular.copy()
    for stream in history.streams:
        pay_day = stream.next_date
        amounts = np.asarray(stream.amounts, dtype=np.int64)
        while (pay_day - start).days < days:
            income[:, (pay_day - start).days] += rng.choice(amounts, size=paths)
            pay_day = add_months(pay_day, 1, stream.day_of_month)

    events = _fixed_events(history, start, days)
    fixed = np.zeros(days, dtype=np.int64)
    for index, amount, _label, _kind in events:
        fixed[index] += amount

    balances = history.balance + np.cumsum(income - spend + fixed[None, :], axis=1)
    return Simulation(
        history=history,
        start=start,
        report_days=report_days,
        months=months,
        paths=paths,
        seed=seed,
        balances=balances,
        income=income,
        spend=spend,
        irregular_income=irregular,
        fixed=fixed,
        fixed_events=events,
    )


def shortfall_probability(balances: np.ndarray) -> float:
    """Share of futures in which the balance goes below zero at least once."""
    if balances.shape[1] == 0:
        return 0.0
    return float((balances.min(axis=1) < 0).mean())


def earliest_risk_day(simulation: Simulation, threshold: float = RISK_PROBABILITY) -> int | None:
    below = (simulation.balances[:, : simulation.report_days] < 0).mean(axis=0)
    hits = np.flatnonzero(below >= threshold)
    return int(hits[0]) if len(hits) else None
