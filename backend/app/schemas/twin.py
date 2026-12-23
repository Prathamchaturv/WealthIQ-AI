from datetime import date as Date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataQuality = Literal["none", "too_little", "thin", "limited", "adequate"]


class DataStatus(BaseModel):
    quality: DataQuality
    history_days: int
    transaction_count: int
    message: str | None
    is_mostly_demo_data: bool


class BalancePercentiles(BaseModel):
    low: Decimal = Field(description="10th percentile")
    median: Decimal
    high: Decimal = Field(description="90th percentile")


class DailyBalance(BalancePercentiles):
    date: Date


class MonthlyOutlook(BaseModel):
    month: Date
    label: str
    end_balance: BalancePercentiles
    lowest_balance: BalancePercentiles
    shortfall_probability: float
    median_income: Decimal
    median_spending: Decimal
    fixed_outflows: Decimal


class RiskDriver(BaseModel):
    kind: Literal["deficit", "irregular_income", "bill", "category", "goals"]
    label: str
    detail: str
    amount: Decimal


class FixedEvent(BaseModel):
    date: Date
    label: str
    kind: Literal["bill", "goal"]
    amount: Decimal


class IncomeStreamOut(BaseModel):
    name: str
    day_of_month: int
    typical_amount: Decimal
    next_date: Date


class Assumptions(BaseModel):
    paths: int
    seed: int
    regular_income: list[IncomeStreamOut]
    regular_payments: list[IncomeStreamOut]
    recurring_bills: int
    bill_payments_removed_from_history: int
    goal_contributions_per_month: Decimal
    transfers_excluded: int
    notes: list[str]


class SimulationResponse(BaseModel):
    currency: str
    available_currencies: list[str]
    data: DataStatus
    starting_balance: Decimal
    horizon_months: int
    summary: str
    shortfall_probability: float | None
    earliest_risk_date: Date | None
    daily: list[DailyBalance]
    monthly: list[MonthlyOutlook]
    drivers: list[RiskDriver]
    upcoming_fixed_events: list[FixedEvent]
    assumptions: Assumptions | None


class AffordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_name: str = Field(min_length=1, max_length=80)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    date: Date | None = None
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")

    @field_validator("item_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Item name cannot be blank.")
        return value


class InstallmentOption(BaseModel):
    months: int
    monthly_amount: Decimal
    shortfall_probability: float
    within_risk_limit: bool


class GoalEffect(BaseModel):
    goal_id: str
    name: str
    date_before: Date | None
    date_after: Date | None
    delay_months: int
    monthly_contribution: Decimal


class AffordResponse(BaseModel):
    currency: str
    item_name: str
    amount: Decimal
    purchase_date: Date
    verdict: Literal["yes", "wait", "no", "unknown"]
    headline: str
    explanation: list[str]
    shortfall_probability: float | None
    shortfall_probability_without: float | None
    risk_limit: float
    risk_window_days: int
    earliest_safe_date: Date | None
    installments: list[InstallmentOption]
    goal_effects: list[GoalEffect]
    goal_note: str | None
    before_after: list[dict[str, Decimal | Date]]
    data: DataStatus


class SafeToSpendResponse(BaseModel):
    currency: str
    amount: Decimal | None
    next_income_date: Date | None
    next_income_source: str | None
    window_days: int
    risk_limit: float
    shortfall_probability_without: float | None
    explanation: str
    data: DataStatus


class BacktestMethod(BaseModel):
    key: Literal["baseline", "seasonal", "prophet"]
    label: str
    description: str
    available: bool
    unavailable_reason: str | None
    net_30d_mae: Decimal | None
    balance_path_mae: Decimal | None
    scaled_net_error: float | None
    windows: int


class BacktestResponse(BaseModel):
    currency: str
    data: DataStatus
    windows: int
    window_days: int
    enough_data: bool
    message: str
    best_method: str | None
    methods: list[BacktestMethod]
