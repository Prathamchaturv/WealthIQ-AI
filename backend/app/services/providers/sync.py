from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import FinancialAccount, ProviderConnection
from app.services.providers.demo import DemoSandboxProvider
from app.services.providers.interface import (
    DemoProviderSession,
    ProviderAlreadyConnectedError,
    ProviderSessionError,
    ProviderSessionRequest,
    ProviderSyncResult,
)


def _account_count(db: Session, *, connection_id: UUID, user_id: UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(FinancialAccount)
        .where(
            FinancialAccount.provider_connection_id == connection_id,
            FinancialAccount.user_id == user_id,
        )
    ) or 0


def connect_demo_provider(
    db: Session, *, user_id: UUID
) -> tuple[ProviderConnection, ProviderSyncResult]:
    provider = DemoSandboxProvider()
    session = provider.create_connection_session(
        db=db,
        user_id=user_id,
        request=ProviderSessionRequest(),
    )
    try:
        accounts = provider.fetch_accounts(db=db, session=session)
        transactions = provider.refresh_transaction_data(session=session)
        account_count, imported_count = provider.import_demo_data(
            db=db,
            user_id=user_id,
            session=session,
            transactions=transactions,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ProviderAlreadyConnectedError(
            "The sandbox connection changed during setup. Refresh and try again."
        ) from None
    return session.connection, ProviderSyncResult(
        account_count=account_count,
        transaction_count=len(transactions),
        imported_count=imported_count,
        duplicate_count=len(transactions) - imported_count,
    )


def refresh_demo_provider(
    db: Session, *, user_id: UUID, connection: ProviderConnection
) -> ProviderSyncResult:
    if connection.status != "active":
        raise ProviderSessionError("Only an active sandbox connection can be refreshed.")
    provider = DemoSandboxProvider()
    session = DemoProviderSession(
        provider_id=connection.provider_id,
        user_id=user_id,
        active=True,
        connection=connection,
    )
    accounts = provider.fetch_accounts(db=db, session=session)
    transactions = provider.refresh_transaction_data(session=session)
    account_count, imported_count = provider.import_demo_data(
        db=db,
        user_id=user_id,
        session=session,
        transactions=transactions,
    )
    db.commit()
    return ProviderSyncResult(
        account_count=max(account_count, len(accounts)),
        transaction_count=len(transactions),
        imported_count=imported_count,
        duplicate_count=len(transactions) - imported_count,
    )


def disconnect_demo_provider(
    db: Session, *, user_id: UUID, connection: ProviderConnection
) -> None:
    if connection.user_id != user_id:
        raise ProviderSessionError("The provider connection does not belong to this user.")
    if connection.status == "disconnected":
        return
    provider = DemoSandboxProvider()
    session = DemoProviderSession(
        provider_id=connection.provider_id,
        user_id=user_id,
        active=True,
        connection=connection,
    )
    provider.disconnect_provider(db=db, session=session)
    db.commit()


def provider_account_count(
    db: Session, *, connection: ProviderConnection
) -> int:
    return _account_count(
        db,
        connection_id=connection.id,
        user_id=connection.user_id,
    )
