from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

InsightType = Literal[
    "spending_trend",
    "budget_warning",
    "bill_risk",
    "cash_flow",
    "savings_opportunity",
    "goal_pacing",
    "subscription_review",
    "money_leak",
    "subscription_price_increase",
]
InsightSeverity = Literal["low", "medium", "high"]

class FinancialInsightResponse(BaseModel):
    id: str
    title: str
    description: str
    insight_type: InsightType
    severity: InsightSeverity
    supporting_data: dict[str, str | int]
    suggested_action: str
    created_at: datetime
    currency: str


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    message: str
    notification_type: Literal["info", "warning", "success"]
    is_read: bool
    created_at: datetime
    related_page: Literal[
        "transactions",
        "budgets",
        "bills",
        "forecasts",
        "goals",
        "insights",
        "twin",
    ] | None = None


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    unread_count: int


class NotificationCountResponse(BaseModel):
    unread_count: int
