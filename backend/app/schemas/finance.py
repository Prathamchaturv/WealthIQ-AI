from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AccountType = Literal["savings", "current", "cash", "credit_card", "wallet", "other"]
Direction = Literal["income", "expense"]
CategoryType = Literal["income", "expense", "both"]
CurrencyCode = str


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=100)
    institution_name: str = Field(min_length=1, max_length=120)
    account_type: AccountType
    opening_balance: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    currency: CurrencyCode = Field(default="INR", pattern=r"^[A-Z]{3}$")

    @field_validator("display_name", "institution_name")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("This field cannot be blank")
        return normalized

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    institution_name: str | None = Field(default=None, min_length=1, max_length=120)
    account_type: AccountType | None = None
    opening_balance: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    currency: CurrencyCode | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    @field_validator("display_name", "institution_name")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("This field cannot be blank")
        return normalized

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_changes(self) -> "AccountUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        for field in (
            "display_name",
            "institution_name",
            "account_type",
            "opening_balance",
            "currency",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class TransactionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID
    category_id: UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    direction: Direction
    description: str = Field(min_length=1, max_length=160)
    merchant: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    occurred_at: datetime
    is_recurring: bool = False

    @field_validator("description")
    @classmethod
    def trim_description(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Description cannot be blank")
        return normalized

    @field_validator("merchant")
    @classmethod
    def normalize_merchant(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        return normalized or None

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("occurred_at")
    @classmethod
    def normalize_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class TransactionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    category_id: UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    direction: Direction | None = None
    description: str | None = Field(default=None, min_length=1, max_length=160)
    merchant: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    occurred_at: datetime | None = None
    is_recurring: bool | None = None

    @field_validator("description")
    @classmethod
    def trim_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Description cannot be blank")
        return normalized

    @field_validator("merchant")
    @classmethod
    def normalize_merchant(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        return normalized or None

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("occurred_at")
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def require_changes(self) -> "TransactionUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        for field in (
            "account_id",
            "amount",
            "direction",
            "description",
            "occurred_at",
            "is_recurring",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    category_type: CategoryType
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Category name cannot be blank")
        return normalized


class CategoryResponse(BaseModel):
    id: UUID
    name: str
    category_type: CategoryType
    color: str | None


class CategorizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant: str | None = Field(default=None, max_length=120)
    description: str = Field(min_length=1, max_length=160)
    direction: Direction


CategorizationSource = Literal[
    "manual",
    "correction",
    "person_tag",
    "dictionary",
    "keyword",
    "local_shop",
    "person_rule",
    "model",
    "llm",
    "fallback",
]


class CategorizationSuggestion(BaseModel):
    category_name: str
    category_type: CategoryType
    confidence: Decimal
    source: CategorizationSource
    reason: str
    needs_review: bool
    counterparty_key: str | None
    counterparty_name: str | None
    is_person: bool


class TransactionResponse(BaseModel):
    id: UUID
    account_id: UUID
    account_name: str
    category_id: UUID | None
    category_name: str | None
    amount: Decimal
    currency: str
    direction: Direction
    description: str
    merchant: str | None
    notes: str | None
    source: str
    is_recurring: bool
    categorization_source: str
    categorization_confidence: Decimal | None
    categorization_reason: str | None
    needs_review: bool
    counterparty_key: str | None
    occurred_at: datetime
    created_at: datetime


class AccountResponse(BaseModel):
    id: UUID
    display_name: str
    institution_name: str
    account_type: AccountType
    currency: str
    opening_balance: Decimal
    current_balance: Decimal
    is_active: bool
    created_at: datetime


class AccountDetailResponse(AccountResponse):
    transactions: list[TransactionResponse]


class TransactionCurrencyTotals(BaseModel):
    currency: str
    income_total: Decimal
    expense_total: Decimal


class TransactionPageResponse(BaseModel):
    items: list[TransactionResponse]
    total: int
    page: int
    page_size: int
    pages: int
    income_total: Decimal
    expense_total: Decimal
    currency_totals: list[TransactionCurrencyTotals] = Field(default_factory=list)


class CashFlowMonth(BaseModel):
    month: str
    income: Decimal
    expenses: Decimal


class ExpenseCategoryTotal(BaseModel):
    name: str
    amount: Decimal
    color: str


class BudgetSummary(BaseModel):
    category: str
    spent: Decimal
    limit: Decimal
    color: str
    percentage_used: Decimal
    warning_level: Literal["normal", "approaching", "exceeded"]


class BillSummary(BaseModel):
    name: str
    amount: Decimal
    currency: str
    frequency: str
    due_date: date


class GoalSummary(BaseModel):
    name: str
    target_amount: Decimal
    current_amount: Decimal
    currency: str
    target_date: date | None
    estimated_completion_date: date | None


class DashboardSummary(BaseModel):
    currency: str
    currencies: list[str]
    month_label: str
    period_label: str
    total_balance: Decimal
    monthly_income: Decimal
    monthly_expenses: Decimal
    savings_rate: Decimal
    cash_flow: list[CashFlowMonth]
    expense_categories: list[ExpenseCategoryTotal]
    recent_transactions: list[TransactionResponse]
    budget_progress: list[BudgetSummary]
    upcoming_bills: list[BillSummary]
    savings_goals: list[GoalSummary]
    monthly_recurring_total: Decimal
    demo_mode: bool


class CSVSampleRow(BaseModel):
    row_number: int
    values: dict[str, str]


class CSVInspectResponse(BaseModel):
    columns: list[str]
    sample_rows: list[CSVSampleRow]
    row_count: int
    delimiter: str


class CSVRowIssue(BaseModel):
    row_number: int
    reason: str
    values: dict[str, str]


class CSVTransactionPreview(BaseModel):
    row_number: int
    occurred_at: datetime
    description: str
    merchant: str | None
    amount: Decimal
    direction: Direction
    category: str | None
    notes: str | None
    duplicate: bool = False


class CSVValidationResponse(BaseModel):
    row_count: int
    valid_count: int
    duplicate_count: int
    invalid_count: int
    valid_preview: list[CSVTransactionPreview]
    duplicate_rows: list[CSVRowIssue]
    invalid_rows: list[CSVRowIssue]


class CSVImportResponse(BaseModel):
    imported_count: int
    duplicate_count: int
    invalid_count: int


class DemoDataStatus(BaseModel):
    eligible: bool
    demo_data_loaded: bool


class DemoDataResponse(BaseModel):
    account_count: int
    transaction_count: int
    budget_count: int
    bill_count: int
    goal_count: int
    notification_count: int
