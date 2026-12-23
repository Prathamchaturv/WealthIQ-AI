"""Setu Account Aggregator adapter, SANDBOX only (FIU side).

Flow: create a consent -> the user approves it on Setu's page -> create a data session
-> fetch the FI data -> map deposit accounts and transactions -> import with duplicate
detection. Everything imported is labelled "Sandbox mock data": Setu's sandbox serves
mock FIP data, not a real bank account.

Built against the request and response shapes in Setu's public docs
(docs.setu.co/data/account-aggregator). Points the docs leave open are configurable:
the auth style (SETU_AA_AUTH_MODE) and the base path (SETU_AA_BASE_URL, add "/v2" if
your Bridge account uses it). See docs/SETU.md.
"""

from __future__ import annotations

import time as time_module
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import FinancialAccount, ProviderConnection, Transaction
from app.services.categorization import Categorizer, get_or_create_category
from app.services.categorization.pipeline import apply_prediction
from app.services.finance import transaction_fingerprint
from app.services.providers.interface import (
    ProviderAccount,
    ProviderAlreadyConnectedError,
    ProviderSession,
    ProviderSessionError,
    ProviderSessionRequest,
    ProviderSyncResult,
    ProviderTransaction,
)

PROVIDER_ID = "setu_aa"
DISPLAY_NAME = "Setu Account Aggregator (sandbox)"
SOURCE = "setu_sandbox"
SANDBOX_LABEL = "Sandbox mock data"
APPROVED = {"ACTIVE", "APPROVED"}
CLOSED = {"REJECTED", "REVOKED", "EXPIRED", "PAUSED"}
READY_SESSION = {"COMPLETED", "PARTIAL"}
FAILED_SESSION = {"EXPIRED", "FAILED"}
READY_ACCOUNT = {"READY", "DELIVERED"}


class SetuConfigError(Exception):
    pass


class SetuAPIError(Exception):
    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def missing_settings(settings: Settings | None = None) -> list[str]:
    settings = settings or get_settings()
    missing = []
    if not settings.setu_aa_enabled:
        missing.append("SETU_AA_ENABLED=true")
    for name in ("client_id", "client_secret", "product_instance_id"):
        if not getattr(settings, f"setu_aa_{name}"):
            missing.append(f"SETU_AA_{name.upper()}")
    if settings.setu_aa_auth_mode == "bearer" and not settings.setu_aa_token_url:
        missing.append("SETU_AA_TOKEN_URL")
    return missing


class SetuClient:
    """Thin HTTP client. Never logs or returns credentials."""

    def __init__(self, settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None):
        self.settings = settings or get_settings()
        missing = missing_settings(self.settings)
        if missing:
            raise SetuConfigError("Setu sandbox is not configured. Missing: " + ", ".join(missing))
        self._http = httpx.Client(
            base_url=self.settings.setu_aa_base_url,
            timeout=self.settings.setu_aa_timeout_seconds,
            transport=transport,
        )
        self._token: str | None = None

    def close(self) -> None:
        self._http.close()

    def _auth_headers(self) -> dict[str, str]:
        settings = self.settings
        headers = {"x-product-instance-id": settings.setu_aa_product_instance_id or ""}
        secret = settings.setu_aa_client_secret.get_secret_value() if settings.setu_aa_client_secret else ""
        if settings.setu_aa_auth_mode == "headers":
            headers["x-client-id"] = settings.setu_aa_client_id or ""
            headers["x-client-secret"] = secret
            return headers
        if self._token is None:
            response = self._http.post(
                settings.setu_aa_token_url or "",
                json={"clientID": settings.setu_aa_client_id, "secret": secret, "grant_type": "client_credentials"},
            )
            body = self._json(response, "Token request")
            token = body.get("access_token") or body.get("accessToken") or (body.get("data") or {}).get("token")
            if not token:
                raise SetuAPIError("Setu token response had no access token.", status=response.status_code)
            self._token = token
        headers["Authorization"] = f"Bearer {self._token}"
        return headers

    @staticmethod
    def _json(response: httpx.Response, action: str) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            code = body.get("errorCode") if isinstance(body, dict) else None
            message = body.get("errorMsg") if isinstance(body, dict) else None
            raise SetuAPIError(
                f"{action} failed at Setu ({response.status_code}{', ' + code if code else ''})"
                + (f": {message}" if message else "."),
                status=response.status_code,
                code=code,
            )
        if not isinstance(body, dict):
            raise SetuAPIError(f"{action}: unexpected response from Setu.", status=response.status_code)
        return body

    def _request(self, method: str, path: str, action: str, **kwargs) -> dict[str, Any]:
        try:
            response = self._http.request(method, path, headers=self._auth_headers(), **kwargs)
        except httpx.HTTPError as error:
            raise SetuAPIError(f"{action}: could not reach Setu ({type(error).__name__}).") from None
        return self._json(response, action)

    def create_consent(self, *, vua: str, data_from: date, data_to: date, months: int) -> dict[str, Any]:
        return self._request(
            "POST",
            "/consents",
            "Create consent",
            json={
                "consentDuration": {"unit": "MONTH", "value": str(months)},
                "vua": vua,
                "dataRange": {"from": _iso(data_from), "to": _iso(data_to, end=True)},
                "context": [],
                "redirectUrl": self.settings.setu_aa_redirect_url,
            },
        )

    def get_consent(self, consent_id: str) -> dict[str, Any]:
        return self._request("GET", f"/consents/{consent_id}", "Get consent")

    def revoke_consent(self, consent_id: str) -> dict[str, Any]:
        return self._request("POST", f"/consents/{consent_id}/revoke", "Revoke consent")

    def create_session(self, *, consent_id: str, data_from: date, data_to: date) -> dict[str, Any]:
        return self._request(
            "POST",
            "/sessions",
            "Create data session",
            json={
                "consentId": consent_id,
                "dataRange": {"from": _iso(data_from), "to": _iso(data_to, end=True)},
                "format": "json",
            },
        )

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/sessions/{session_id}", "Get data session")


def _iso(day: date, *, end: bool = False) -> str:
    moment = datetime.combine(day, time.max if end else time.min, timezone.utc).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(text[:10]), time(12), timezone.utc)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass
class SetuAccountData:
    account: ProviderAccount
    masked_number: str | None
    current_balance: Decimal
    transactions: list[ProviderTransaction] = field(default_factory=list)


@dataclass
class MappedFIData:
    accounts: list[SetuAccountData]
    skipped_accounts: int
    skipped_transactions: int


def map_fi_data(session: dict[str, Any]) -> MappedFIData:
    """Map Setu's FI data (deposit accounts) to WealthIQ's provider rows.

    Accepts the GET /sessions shape (fips[].accounts[].data.account) and the webhook
    shape (data.decryptedFI.account); the docs show both, and both "FIstatus" and "status".
    """
    accounts: list[SetuAccountData] = []
    skipped_accounts = skipped_transactions = 0
    for fip in session.get("fips") or []:
        for entry in fip.get("accounts") or []:
            status = str(entry.get("FIstatus") or entry.get("status") or "").upper()
            data = entry.get("data") or {}
            account = data.get("account") or (data.get("decryptedFI") or {}).get("account")
            if (status and status not in READY_ACCOUNT) or not account:
                skipped_accounts += 1
                continue
            if str(account.get("type", "deposit")).lower() != "deposit":
                skipped_accounts += 1  # only bank (deposit) accounts are supported
                continue
            summary = account.get("summary") or {}
            masked = entry.get("maskedAccNumber") or account.get("maskedAccNumber")
            external_id = str(entry.get("linkRefNumber") or account.get("linkedAccRef") or masked or "")
            if not external_id:
                skipped_accounts += 1
                continue
            currency = str(summary.get("currency") or "INR").upper()[:3]
            balance = _decimal(summary.get("currentBalance")) or Decimal("0.00")
            rows: list[ProviderTransaction] = []
            for raw in ((account.get("transactions") or {}).get("transaction") or []):
                amount = _decimal(raw.get("amount"))
                occurred = _timestamp(raw.get("transactionTimestamp")) or _timestamp(raw.get("valueDate"))
                kind = str(raw.get("type") or "").upper()
                if amount is None or amount <= 0 or occurred is None or kind not in {"CREDIT", "DEBIT"}:
                    skipped_transactions += 1
                    continue
                narration = " ".join(str(raw.get("narration") or raw.get("mode") or "Bank transaction").split())
                txn_id = raw.get("txnId")
                rows.append(
                    ProviderTransaction(
                        external_id=f"setu:{txn_id}" if txn_id else None,
                        occurred_at=occurred,
                        description=narration[:160],
                        amount=amount,
                        direction="income" if kind == "CREDIT" else "expense",
                        merchant=None,
                        category=None,
                        notes=f"{SANDBOX_LABEL} via Setu AA" + (f" ({raw.get('mode')})" if raw.get("mode") else ""),
                        is_recurring=False,
                    )
                )
            fip_id = fip.get("fipID") or fip.get("fipId") or "Setu sandbox FIP"
            accounts.append(
                SetuAccountData(
                    account=ProviderAccount(
                        external_id=external_id,
                        display_name=f"Sandbox {str(summary.get('type') or 'deposit').title()}"
                        + (f" {str(masked)[-4:]}" if masked else ""),
                        institution_name=f"{fip_id} ({SANDBOX_LABEL})"[:120],
                        account_type="savings" if str(summary.get("type", "")).upper() == "SAVINGS" else "current",
                        currency=currency,
                        opening_balance=balance,
                    ),
                    masked_number=str(masked) if masked else None,
                    current_balance=balance,
                    transactions=rows,
                )
            )
    return MappedFIData(accounts, skipped_accounts, skipped_transactions)


@dataclass
class SetuProviderSession(ProviderSession):
    connection: ProviderConnection
    consent_status: str | None = None
    data: MappedFIData | None = None


class SetuSandboxProvider:
    """Setu AA (sandbox) behind WealthIQ's FinancialDataProvider interface."""

    provider_id = PROVIDER_ID
    display_name = DISPLAY_NAME

    def __init__(
        self,
        *,
        client_factory: Callable[[], SetuClient] = SetuClient,
        poll_attempts: int = 8,
        poll_seconds: float = 2.0,
        sleep: Callable[[float], None] = time_module.sleep,
    ):
        self._client_factory = client_factory
        self.poll_attempts = poll_attempts
        self.poll_seconds = poll_seconds
        self._sleep = sleep

    # --- FinancialDataProvider interface -------------------------------------------------

    def create_connection_session(
        self, *, db: Session, user_id: UUID, request: ProviderSessionRequest
    ) -> SetuProviderSession:
        """Create a consent request. The user must approve it at ``connection.consent_url``."""
        if not request.vua:
            raise ProviderSessionError("A Setu consent needs the customer's mobile number or VUA.")
        existing = db.scalar(
            select(ProviderConnection.id).where(
                ProviderConnection.user_id == user_id,
                ProviderConnection.provider_id == PROVIDER_ID,
                ProviderConnection.status.in_(("pending", "active")),
            )
        )
        if existing is not None:
            raise ProviderAlreadyConnectedError(
                "A Setu sandbox connection is already open. Refresh or disconnect it first."
            )
        today = datetime.now(timezone.utc).date()
        client = self._client_factory()
        try:
            consent = client.create_consent(
                vua=request.vua,
                data_from=today - timedelta(days=31 * request.months),
                data_to=today,
                months=request.months,
            )
        finally:
            client.close()
        consent_id, url = consent.get("id"), consent.get("url")
        if not consent_id or not url:
            raise SetuAPIError("Setu did not return a consent id and approval URL.")
        connection = ProviderConnection(
            user_id=user_id,
            provider_id=PROVIDER_ID,
            display_name=DISPLAY_NAME,
            connection_mode="sandbox",
            status="pending",
            created_at=datetime.now(timezone.utc),
            external_reference=str(consent_id)[:120],
            external_status=str(consent.get("status") or "PENDING")[:20],
            consent_url=str(url)[:500],
        )
        db.add(connection)
        db.flush()
        return SetuProviderSession(PROVIDER_ID, user_id, True, connection, connection.external_status)

    def fetch_accounts(self, *, db: Session, session: ProviderSession) -> list[ProviderAccount]:
        del db
        data = self._data(self._session(session))
        return [item.account for item in data.accounts] if data else []

    def fetch_transactions(self, *, session: ProviderSession) -> list[ProviderTransaction]:
        data = self._data(self._session(session))
        return [row for item in data.accounts for row in item.transactions] if data else []

    def refresh_transaction_data(self, *, session: ProviderSession) -> list[ProviderTransaction]:
        setu_session = self._session(session)
        setu_session.data = None
        return self.fetch_transactions(session=setu_session)

    def disconnect_provider(self, *, db: Session, session: ProviderSession) -> None:
        setu_session = self._session(session)
        connection = setu_session.connection
        if connection.external_reference and connection.status != "disconnected":
            try:
                client = self._client_factory()
                try:
                    client.revoke_consent(connection.external_reference)
                finally:
                    client.close()
                connection.external_status = "REVOKED"
            except (SetuAPIError, SetuConfigError):
                pass  # closing locally still stops all further fetches
        _close(db, connection)
        setu_session.active = False

    # --- Workflow used by the API ----------------------------------------------------------

    def session_for(self, connection: ProviderConnection) -> SetuProviderSession:
        return SetuProviderSession(
            PROVIDER_ID, connection.user_id, connection.status != "disconnected", connection, connection.external_status
        )

    def sync(self, db: Session, *, connection: ProviderConnection) -> ProviderSyncResult:
        """Check the consent; once approved, fetch the data and import it."""
        session = self.session_for(connection)
        if not session.active or not connection.external_reference:
            raise ProviderSessionError("This Setu connection is closed. Start a new consent.")
        self.refresh_transaction_data(session=session)
        if session.consent_status in CLOSED:
            _close(db, connection)
            return ProviderSyncResult(0, 0, 0, 0)
        if session.data is None:
            return ProviderSyncResult(0, 0, 0, 0)  # still waiting for the user's approval
        return import_fi_data(db, connection=connection, mapped=session.data)

    def _session(self, session: ProviderSession) -> SetuProviderSession:
        if not isinstance(session, SetuProviderSession) or not session.active:
            raise ProviderSessionError("The Setu connection is not active.")
        return session

    def _data(self, session: SetuProviderSession) -> MappedFIData | None:
        """Fetch FI data once per session: consent check, data session, poll, map."""
        if session.data is not None:
            return session.data
        connection = session.connection
        client = self._client_factory()
        try:
            consent = client.get_consent(connection.external_reference or "")
            status = str(consent.get("status") or "PENDING").upper()
            session.consent_status = connection.external_status = status[:20]
            if status not in APPROVED:
                return None
            connection.status = "active"
            today = datetime.now(timezone.utc).date()
            created = connection.created_at.date() if connection.created_at else today
            data_session = client.create_session(
                consent_id=connection.external_reference or "",
                data_from=created - timedelta(days=186),
                data_to=today,
            )
            session_id = data_session.get("id")
            if not session_id:
                raise SetuAPIError("Setu did not return a data session id.")
            for attempt in range(self.poll_attempts):
                data_session = client.get_session(str(session_id))
                session_status = str(data_session.get("status") or "PENDING").upper()
                if session_status in READY_SESSION | FAILED_SESSION:
                    break
                if attempt + 1 < self.poll_attempts:
                    self._sleep(self.poll_seconds)
            else:
                raise ProviderSessionError("Setu is still preparing the data. Refresh again in a minute.")
            if session_status in FAILED_SESSION:
                raise ProviderSessionError(
                    f"Setu's data session ended with status {session_status}. Refresh to try again."
                )
        finally:
            client.close()
        session.data = map_fi_data(data_session)
        return session.data


def _close(db: Session, connection: ProviderConnection) -> None:
    connection.status = "disconnected"
    connection.disconnected_at = datetime.now(timezone.utc)
    for account in db.scalars(
        select(FinancialAccount).where(
            FinancialAccount.user_id == connection.user_id,
            FinancialAccount.provider_connection_id == connection.id,
        )
    ):
        account.is_active = False


def import_fi_data(db: Session, *, connection: ProviderConnection, mapped: MappedFIData) -> ProviderSyncResult:
    """Create or update accounts and add new transactions, skipping duplicates.

    A transaction is a duplicate if its Setu txnId was imported before, or if one with the
    same date, amount, direction and narration already exists on that account.
    """
    user_id = connection.user_id
    categorizer = Categorizer(db, user_id=user_id)
    total = imported = duplicates = 0
    for data in mapped.accounts:
        account = db.scalar(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.provider_connection_id == connection.id,
                FinancialAccount.display_name == data.account.display_name,
            )
        )
        if account is None:
            account = FinancialAccount(
                user_id=user_id,
                provider_connection_id=connection.id,
                display_name=data.account.display_name[:100],
                institution_name=data.account.institution_name,
                account_type=data.account.account_type,
                currency=data.account.currency,
                opening_balance=Decimal("0.00"),
                last_four=data.masked_number[-4:] if data.masked_number and data.masked_number[-4:].isdigit() else None,
                is_active=True,
            )
            db.add(account)
            db.flush()
        account.is_active = True
        seen: set[str] = set()
        for row in data.transactions:
            total += 1
            fingerprint = transaction_fingerprint(
                account_id=account.id,
                occurred_at=row.occurred_at,
                amount=row.amount,
                direction=row.direction,
                description=row.description,
                merchant=row.merchant,
            )
            same = [Transaction.fingerprint == fingerprint]
            if row.external_id:
                same.append(Transaction.provider_transaction_id == row.external_id)
            exists = fingerprint in seen or db.scalar(
                select(Transaction.id).where(
                    Transaction.user_id == user_id,
                    Transaction.financial_account_id == account.id,
                    or_(*same),
                )
            )
            if exists:
                duplicates += 1
                continue
            seen.add(fingerprint)
            prediction = categorizer.predict(row.merchant, row.description, row.direction)
            category = get_or_create_category(db, user_id=user_id, name=prediction.name, direction=row.direction)
            transaction = Transaction(
                user_id=user_id,
                financial_account_id=account.id,
                category_id=category.id if category else None,
                amount=row.amount,
                currency=account.currency,
                direction=row.direction,
                description=row.description,
                merchant=row.merchant,
                notes=row.notes,
                source=SOURCE,
                is_recurring=False,
                fingerprint=fingerprint,
                provider_transaction_id=row.external_id,
                occurred_at=row.occurred_at,
            )
            apply_prediction(transaction, prediction)
            db.add(transaction)
            db.flush()
            imported += 1
        # Opening balance = Setu's current balance minus everything imported for this account,
        # so the app shows the same balance as the sandbox FIP.
        income = expense = Decimal("0.00")
        for direction, amount in db.execute(
            select(Transaction.direction, Transaction.amount).where(
                Transaction.user_id == user_id, Transaction.financial_account_id == account.id
            )
        ):
            if direction == "income":
                income += amount
            else:
                expense += amount
        account.opening_balance = max(Decimal("0.00"), data.current_balance - income + expense)
    connection.last_synced_at = datetime.now(timezone.utc)
    return ProviderSyncResult(
        account_count=len(mapped.accounts),
        transaction_count=total,
        imported_count=imported,
        duplicate_count=duplicates,
    )
