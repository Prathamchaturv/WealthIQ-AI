from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.finance import TransactionResponse

Relationship = Literal["friend", "family", "landlord", "maid", "tutor", "other"]


CheckContext = Literal["review", "spot_check"]


class CategoryChoice(BaseModel):
    category_id: UUID | None
    category_name: str
    confidence: Decimal


class ReviewItem(BaseModel):
    transaction: TransactionResponse
    counterparty_name: str | None
    is_person: bool
    group_size: int = 1
    alternatives: list[CategoryChoice] = []


class ReviewQueueResponse(BaseModel):
    total: int
    group_total: int
    threshold: Decimal
    items: list[ReviewItem]


class ReviewResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    remember: bool = True
    context: CheckContext = "review"


class ReviewResolutionResponse(BaseModel):
    transaction: TransactionResponse
    also_updated: int


class PersonTagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counterparty_key: str = Field(min_length=1, max_length=120)
    display_name: str | None = Field(default=None, max_length=120)
    relationship: Relationship
    category_id: UUID | None = None


class PersonTagResponse(BaseModel):
    id: UUID
    counterparty_key: str
    display_name: str
    relationship: Relationship
    category_id: UUID | None
    category_name: str | None
    created_at: datetime


class PersonTagResult(BaseModel):
    tag: PersonTagResponse
    updated_count: int


class PersonSuggestion(BaseModel):
    counterparty_key: str
    display_name: str
    transaction_count: int
    last_seen: datetime


class PeopleResponse(BaseModel):
    tagged: list[PersonTagResponse]
    suggestions: list[PersonSuggestion]


class ReviewAccept(BaseModel):
    """Accept the current guess for each transaction, as if the user had chosen it."""

    model_config = ConfigDict(extra="forbid")

    transaction_ids: list[UUID] = Field(min_length=1, max_length=200)
    remember: bool = True
    context: CheckContext = "review"


class ReviewAcceptResponse(BaseModel):
    accepted: int
    skipped: int
    also_updated: int


class SpotCheckResponse(BaseModel):
    items: list[ReviewItem]
    already_checked: int


class AgreementRate(BaseModel):
    checked: int
    agreed: int
    rate: float | None
    interval_low: float | None
    interval_high: float | None
    low_sample: bool


class SourceAgreement(AgreementRate):
    source: str


class BandAgreement(AgreementRate):
    band: str


class SourceCount(BaseModel):
    source: str
    count: int


class Coverage(BaseModel):
    total_transactions: int
    predicted: int
    manual: int
    other: int
    needs_review: int
    auto_categorized: int
    by_source: list[SourceCount]


class Confusion(BaseModel):
    predicted: str
    chosen: str
    count: int


class BenchmarkSegment(BaseModel):
    rows: int | None
    accuracy: float | None
    auto_categorized_share: float | None
    review_share: float | None
    accuracy_when_auto: float | None
    old_method_accuracy: float | None


class BenchmarkSummary(BaseModel):
    generated_at: str | None
    threshold: str | None
    warning: str | None
    segments: dict[str, BenchmarkSegment]


class Benchmarks(BaseModel):
    generated: BenchmarkSummary | None
    real: BenchmarkSummary | None


class AccuracyResponse(BaseModel):
    checks_total: int = 0
    checks_on_generated_data: int = 0
    coverage: Coverage
    spot_check: AgreementRate
    review: AgreementRate
    edits: AgreementRate
    by_source: list[SourceAgreement]
    by_confidence: list[BandAgreement]
    confusions: list[Confusion]
    benchmarks: Benchmarks
