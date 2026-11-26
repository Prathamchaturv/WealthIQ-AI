from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialAccount
from app.services.csv_import import CSVInputError, parse_mapped_rows, read_csv_document
from app.services.providers.interface import (
    CSVImportSession,
    ProviderAccount,
    ProviderSession,
    ProviderSessionError,
    ProviderSessionRequest,
    ProviderTransaction,
)


class CSVImportProvider:
    provider_id = "csv_import"

    def create_connection_session(
        self,
        *,
        db: Session,
        user_id: UUID,
        request: ProviderSessionRequest,
    ) -> CSVImportSession:
        del db
        if request.content is None or request.mapping is None:
            raise ProviderSessionError("CSV import requires file content and a column mapping.")
        document = read_csv_document(request.content)
        return CSVImportSession(
            provider_id=self.provider_id,
            user_id=user_id,
            active=True,
            content=request.content,
            mapping=request.mapping,
            document=document,
        )

    def fetch_accounts(
        self, *, db: Session, session: ProviderSession
    ) -> list[ProviderAccount]:
        csv_session = self._session(session)
        account = db.scalar(
            select(FinancialAccount).where(
                FinancialAccount.id == csv_session.mapping.account_id,
                FinancialAccount.user_id == csv_session.user_id,
            )
        )
        if account is None:
            return []
        return [
            ProviderAccount(
                external_id=str(account.id),
                display_name=account.display_name,
                institution_name=account.institution_name,
                account_type=account.account_type,
                currency=account.currency,
                opening_balance=account.opening_balance,
                local_account_id=account.id,
            )
        ]

    def fetch_transactions(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]:
        csv_session = self._session(session)
        if csv_session.document is None:
            raise ProviderSessionError("The CSV upload session is no longer available.")
        result = parse_mapped_rows(csv_session.document, csv_session.mapping)
        csv_session.invalid_rows = result.invalid_rows
        return [
            ProviderTransaction(
                external_id=None,
                occurred_at=row.occurred_at,
                description=row.description,
                amount=row.amount,
                direction=row.direction,
                merchant=row.merchant,
                category=row.category,
                notes=row.notes,
                is_recurring=row.is_recurring,
                fingerprint=row.fingerprint,
                row_number=row.row_number,
                values=row.values,
            )
            for row in result.parsed_rows
        ]

    def refresh_transaction_data(
        self, *, session: ProviderSession
    ) -> list[ProviderTransaction]:
        return self.fetch_transactions(session=session)

    def disconnect_provider(
        self, *, db: Session, session: ProviderSession
    ) -> None:
        del db
        csv_session = self._session(session)
        csv_session.content = b""
        csv_session.document = None
        csv_session.invalid_rows.clear()
        csv_session.active = False

    def _session(self, session: ProviderSession) -> CSVImportSession:
        if not isinstance(session, CSVImportSession) or not session.active:
            raise ProviderSessionError("The CSV upload session is not active.")
        return session
