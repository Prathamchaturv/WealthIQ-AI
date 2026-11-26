from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialAccount, ProviderConnection, Transaction
from app.services.categorization import get_or_create_category
from app.services.finance import transaction_fingerprint
from app.services.providers.interface import (
    DemoProviderSession,
    ProviderAccount,
    ProviderAlreadyConnectedError,
    ProviderSession,
    ProviderSessionError,
    ProviderSessionRequest,
    ProviderTransaction,
)

class DemoSandboxProvider:
    provider_id = "demo_sandbox"
    display_name = "WealthIQ Sandbox Bank"

    def create_connection_session(
        self,
        *,
        db: Session,
        user_id: UUID,
        request: ProviderSessionRequest,
    ) -> DemoProviderSession:
        del request
        existing = db.scalar(
            select(ProviderConnection.id).where(
                ProviderConnection.user_id == user_id,
                ProviderConnection.provider_id == self.provider_id,
                ProviderConnection.status.in_(("pending", "active")),
            )
        )
        if existing is not None:
            raise ProviderAlreadyConnectedError(
                "A WealthIQ Sandbox connection is already active."
            )
        connection = ProviderConnection(
            user_id=user_id,
            provider_id=self.provider_id,
            display_name=self.display_name,
            connection_mode="sandbox",
            status="pending",
            created_at=datetime.now(timezone.utc),
        )
        db.add(connection)
        db.flush()
        return DemoProviderSession(
            provider_id=self.provider_id,
            user_id=user_id,
            active=True,
            connection=connection,
        )

    def fetch_accounts(
        self, *, db: Session, session: ProviderSession
    ) -> list[ProviderAccount]:
        del db
        demo_session = self._session(session)
        return [
            ProviderAccount(
                external_id="sandbox-savings",
                display_name="Sandbox Savings",
                institution_name=self.display_name,
                account_type="savings",
                currency="INR",
                opening_balance=Decimal("40000.00"),
            )
        ]

    def fetch_transactions(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]:
        demo_session = self._session(session)
        anchor = demo_session.connection.created_at
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=timezone.utc)
        else:
            anchor = anchor.astimezone(timezone.utc)
        anchor_date = anchor.date()
        records = (
            (28, "Salary deposit", "Acme Technologies", "85000.00", "income", "Salary"),
            (23, "Apartment rent", "Maple Residency", "23000.00", "expense", "Housing"),
            (16, "Monthly groceries", "Fresh Market", "4200.00", "expense", "Groceries"),
            (10, "Electricity bill", "City Power", "1800.00", "expense", "Utilities"),
            (4, "Metro and taxi", "City Transit", "760.00", "expense", "Transportation"),
            (1, "Dinner with friends", "Olive Kitchen", "1250.00", "expense", "Food & Dining"),
        )
        return [
            ProviderTransaction(
                external_id=f"sample-{index + 1}",
                occurred_at=datetime.combine(
                    anchor_date - timedelta(days=days_ago),
                    time(hour=12),
                    timezone.utc,
                ),
                description=description,
                merchant=merchant,
                amount=Decimal(amount),
                direction=direction,
                category=category,
                notes=None,
                is_recurring=False,
            )
            for index, (days_ago, description, merchant, amount, direction, category)
            in enumerate(records)
        ]

    def refresh_transaction_data(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]:
        return self.fetch_transactions(session=session)

    def disconnect_provider(
        self, *, db: Session, session: ProviderSession
    ) -> None:
        demo_session = self._session(session)
        demo_session.connection.status = "disconnected"
        demo_session.connection.disconnected_at = datetime.now(timezone.utc)
        accounts = db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.user_id == demo_session.user_id,
                FinancialAccount.provider_connection_id == demo_session.connection.id,
            )
        )
        for account in accounts:
            account.is_active = False
        demo_session.active = False

    def import_demo_data(
        self,
        *,
        db: Session,
        user_id: UUID,
        session: ProviderSession,
        transactions: list[ProviderTransaction] | None = None,
    ) -> tuple[int, int]:
        demo_session = self._session(session)
        accounts = self.fetch_accounts(db=db, session=demo_session)
        transaction_rows = (
            transactions
            if transactions is not None
            else self.fetch_transactions(session=demo_session)
        )
        local_accounts: dict[str, FinancialAccount] = {}
        for provider_account in accounts:
            account = db.scalar(
                select(FinancialAccount).where(
                    FinancialAccount.user_id == user_id,
                    FinancialAccount.provider_connection_id == demo_session.connection.id,
                    FinancialAccount.display_name == provider_account.display_name,
                )
            )
            if account is None:
                account = FinancialAccount(
                    user_id=user_id,
                    provider_connection_id=demo_session.connection.id,
                    display_name=provider_account.display_name,
                    institution_name=provider_account.institution_name,
                    account_type=provider_account.account_type,
                    currency=provider_account.currency,
                    opening_balance=provider_account.opening_balance,
                    is_active=True,
                )
                db.add(account)
                db.flush()
            local_accounts[provider_account.external_id] = account

        imported = 0
        duplicates = 0
        for row in transaction_rows:
            account = local_accounts["sandbox-savings"]
            fingerprint = transaction_fingerprint(
                account_id=account.id,
                occurred_at=row.occurred_at,
                amount=row.amount,
                direction=row.direction,
                description=row.description,
                merchant=row.merchant,
            )
            existing = None
            if row.external_id is not None:
                existing = db.scalar(
                    select(Transaction).where(
                        Transaction.user_id == user_id,
                        Transaction.financial_account_id == account.id,
                        Transaction.provider_transaction_id == row.external_id,
                    )
                )
            if existing is None:
                existing = db.scalar(
                    select(Transaction).where(
                        Transaction.user_id == user_id,
                        Transaction.financial_account_id == account.id,
                        Transaction.fingerprint == fingerprint,
                    )
                )
            if existing is not None:
                if (
                    row.external_id is not None
                    and existing.provider_transaction_id is None
                ):
                    existing.provider_transaction_id = row.external_id
                duplicates += 1
                continue
            category = get_or_create_category(
                db,
                user_id=user_id,
                name=row.category or "Other",
                direction=row.direction,
            )
            db.add(
                Transaction(
                    user_id=user_id,
                    financial_account_id=account.id,
                    category_id=category.id,
                    amount=row.amount,
                    currency=account.currency,
                    direction=row.direction,
                    description=row.description,
                    merchant=row.merchant,
                    notes=row.notes,
                    source="demo",
                    is_recurring=row.is_recurring,
                    fingerprint=fingerprint,
                    provider_transaction_id=row.external_id,
                    categorization_source="demo",
                    categorization_confidence=None,
                    occurred_at=row.occurred_at,
                )
            )
            imported += 1
        demo_session.connection.status = "active"
        demo_session.connection.last_synced_at = datetime.now(timezone.utc)
        return len(accounts), imported

    def _session(self, session: ProviderSession) -> DemoProviderSession:
        if not isinstance(session, DemoProviderSession) or not session.active:
            raise ProviderSessionError("The sandbox connection session is not active.")
        return session


def disconnect_connection(
    db: Session, *, connection: ProviderConnection
) -> None:
    session = DemoProviderSession(
        provider_id=connection.provider_id,
        user_id=connection.user_id,
        active=True,
        connection=connection,
    )
    DemoSandboxProvider().disconnect_provider(db=db, session=session)
