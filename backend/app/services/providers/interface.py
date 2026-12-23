from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import ProviderConnection
from app.schemas.finance import CSVRowIssue
from app.services.csv_import import CSVDocument, CSVMapping


@dataclass(frozen=True)
class ProviderSessionRequest:
    content: bytes | None = None
    mapping: CSVMapping | None = None
    # Account Aggregator consent: the customer's virtual user address and months of data.
    vua: str | None = None
    months: int = 6


@dataclass
class ProviderSession:
    provider_id: str
    user_id: UUID
    active: bool


@dataclass
class DemoProviderSession(ProviderSession):
    connection: ProviderConnection


@dataclass
class CSVImportSession(ProviderSession):
    content: bytes
    mapping: CSVMapping
    document: CSVDocument | None
    invalid_rows: list[CSVRowIssue] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderAccount:
    external_id: str
    display_name: str
    institution_name: str
    account_type: str
    currency: str
    opening_balance: Decimal
    local_account_id: UUID | None = None


@dataclass(frozen=True)
class ProviderTransaction:
    external_id: str | None
    occurred_at: datetime
    description: str
    amount: Decimal
    direction: str
    merchant: str | None
    category: str | None
    notes: str | None
    is_recurring: bool
    fingerprint: str | None = None
    row_number: int | None = None
    values: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderSyncResult:
    account_count: int
    transaction_count: int
    imported_count: int
    duplicate_count: int


class ProviderAlreadyConnectedError(Exception):
    pass


class ProviderSessionError(Exception):
    pass


class FinancialDataProvider(Protocol):
    provider_id: str

    def create_connection_session(
        self,
        *,
        db: Session,
        user_id: UUID,
        request: ProviderSessionRequest,
    ) -> ProviderSession: ...

    def fetch_accounts(
        self, *, db: Session, session: ProviderSession
    ) -> list[ProviderAccount]: ...

    def fetch_transactions(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]: ...

    def refresh_transaction_data(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]: ...

    def disconnect_provider(
        self, *, db: Session, session: ProviderSession
    ) -> None: ...
