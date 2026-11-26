from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

ForecastHorizon = Literal["30d", "3m", "6m", "12m"]
ForecastGranularity = Literal["day", "month"]
ForecastMethod = Literal[
    "weekday_average",
    "daily_moving_average",
    "monthly_average",
    "monthly_daily_baseline",
]


class CashFlowForecastPoint(BaseModel):
    period_start: date
    period_label: str
    income: Decimal
    expenses: Decimal
    net_cash_flow: Decimal
    ending_balance: Decimal | None


class CashFlowForecastResponse(BaseModel):
    currency: str
    available_currencies: list[str]
    horizon: ForecastHorizon
    granularity: ForecastGranularity
    method: ForecastMethod
    method_label: str
    explanation: str
    data_sufficiency: Literal["limited", "adequate"]
    data_sufficiency_warning: str | None
    history_days: int
    transaction_count: int
    historical: list[CashFlowForecastPoint]
    forecast: list[CashFlowForecastPoint]
    current_balance: Decimal
    expected_income: Decimal
    expected_expenses: Decimal
    expected_net_cash_flow: Decimal
    projected_ending_balance: Decimal
