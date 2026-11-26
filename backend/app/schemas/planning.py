from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Frequency = Literal["weekly", "monthly", "quarterly", "yearly"]


class BudgetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")


class BudgetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def require_changes(self) -> "BudgetUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        if "category_id" in self.model_fields_set and self.category_id is None:
            raise ValueError("category_id cannot be null")
        if "amount" in self.model_fields_set and self.amount is None:
            raise ValueError("amount cannot be null")
        return self


class BudgetResponse(BaseModel):
    id: UUID
    category_id: UUID
    category_name: str
    amount: Decimal
    currency: str
    spent: Decimal
    remaining: Decimal
    percentage_used: Decimal
    warning_level: Literal["normal", "approaching", "exceeded"]
    period_start: date
    period_end: date


class RecurringBillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    frequency: Frequency = "monthly"
    due_date: date

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized


class RecurringBillUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    frequency: Frequency | None = None
    due_date: date | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def require_changes(self) -> "RecurringBillUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        for field in ("name", "amount", "frequency", "due_date", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class RecurringBillResponse(BaseModel):
    id: UUID
    category_id: UUID | None
    category_name: str | None
    name: str
    amount: Decimal
    currency: str
    frequency: Frequency
    due_date: date
    last_paid_at: datetime | None
    is_active: bool


class RecurringCandidate(BaseModel):
    merchant: str
    amount: Decimal
    currency: str
    frequency: Frequency
    next_due_date: date
    occurrence_count: int
    confidence: Decimal
    category_id: UUID | None
    category_name: str | None


class SavingsGoalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    target_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    current_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    target_date: date | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def initial_amount_within_target(self) -> "SavingsGoalCreate":
        if self.current_amount > self.target_amount:
            raise ValueError("Current amount cannot exceed the target amount")
        return self


class SavingsGoalUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    target_date: date | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def require_changes(self) -> "SavingsGoalUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if "target_amount" in self.model_fields_set and self.target_amount is None:
            raise ValueError("target_amount cannot be null")
        return self


class SavingsContributionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class SavingsContributionResponse(BaseModel):
    id: UUID
    amount: Decimal
    note: str | None
    contributed_at: datetime


class SavingsGoalResponse(BaseModel):
    id: UUID
    name: str
    target_amount: Decimal
    current_amount: Decimal
    currency: str
    target_date: date | None
    estimated_completion_date: date | None
    progress_percentage: Decimal
    contribution_count: int
    created_at: datetime
