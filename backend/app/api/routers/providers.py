from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_trusted_origin
from app.db.session import get_db
from app.models import ProviderConnection, User
from app.schemas.providers import (
    ProviderCatalogItem,
    ProviderCatalogResponse,
    ProviderConnectionResponse,
    ProviderSyncResponse,
    SetuConsentRequest,
)
from app.services.providers.interface import (
    ProviderAlreadyConnectedError,
    ProviderSessionError,
    ProviderSessionRequest,
)
from app.services.providers.setu import (
    PROVIDER_ID as SETU_PROVIDER_ID,
    SANDBOX_LABEL,
    SetuAPIError,
    SetuConfigError,
    SetuSandboxProvider,
    missing_settings,
)
from app.services.providers.sync import (
    connect_demo_provider,
    disconnect_demo_provider,
    provider_account_count,
    refresh_demo_provider,
)

router = APIRouter(tags=["financial providers"])
protected_mutation = [Depends(require_trusted_origin)]
REAL_PROVIDER_NOTE = (
    "No live provider adapter is enabled. Plaid's current financial-product "
    "coverage list does not include India, and Salt Edge currently lists zero "
    "Indian banks for Account Information. Demo and CSV workflows remain available."
)


def _connection_response(
    db: Session, connection: ProviderConnection
) -> ProviderConnectionResponse:
    return ProviderConnectionResponse(
        id=connection.id,
        provider_id=connection.provider_id,
        display_name=connection.display_name,
        connection_mode=connection.connection_mode,
        status=connection.status,
        created_at=connection.created_at,
        last_synced_at=connection.last_synced_at,
        disconnected_at=connection.disconnected_at,
        account_count=provider_account_count(db, connection=connection),
        external_status=connection.external_status,
        consent_url=connection.consent_url if connection.status == "pending" else None,
        data_label=SANDBOX_LABEL if connection.connection_mode == "sandbox" else None,
    )


def setu_provider() -> SetuSandboxProvider:
    """Dependency so tests can swap in a mocked Setu transport."""
    return SetuSandboxProvider()


def _setu_error(error: Exception) -> HTTPException:
    if isinstance(error, SetuConfigError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
    if isinstance(error, SetuAPIError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error))
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))


def _owned_demo_connection(
    db: Session, *, user_id: UUID, connection_id: UUID
) -> ProviderConnection:
    connection = db.scalar(
        select(ProviderConnection).where(
            ProviderConnection.id == connection_id,
            ProviderConnection.user_id == user_id,
            ProviderConnection.provider_id.in_(("demo_sandbox", SETU_PROVIDER_ID)),
        )
    )
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Provider connection not found.",
        )
    return connection


@router.get("/api/providers", response_model=ProviderCatalogResponse)
def list_providers(
    current_user: User = Depends(get_current_user),
) -> ProviderCatalogResponse:
    del current_user
    return ProviderCatalogResponse(
        providers=[
            ProviderCatalogItem(
                provider_id="csv_import",
                display_name="CSV statement import",
                mode="file_import",
                available=True,
                bank_connection=False,
                description=(
                    "Upload and review a statement in Transactions. Files are "
                    "processed for the current import and are not retained as a connection."
                ),
            ),
            ProviderCatalogItem(
                provider_id="demo_sandbox",
                display_name="WealthIQ Sandbox Bank",
                mode="sandbox",
                available=True,
                bank_connection=False,
                description=(
                    "Imports clearly labeled, synthetic INR accounts and transactions. "
                    "It never contacts a bank."
                ),
            ),
            ProviderCatalogItem(
                provider_id=SETU_PROVIDER_ID,
                display_name="Setu Account Aggregator (sandbox)",
                mode="sandbox",
                available=not missing_settings(),
                bank_connection=False,
                data_label=SANDBOX_LABEL,
                missing_settings=missing_settings(),
                description=(
                    "Consent, data session and fetch through Setu's Account Aggregator "
                    "sandbox. Setu's sandbox serves mock bank data, so everything imported is "
                    "labelled Sandbox mock data. No real bank account is connected."
                ),
            ),
        ],
        real_provider_available=False,
        real_provider_note=REAL_PROVIDER_NOTE,
    )


@router.get(
    "/api/providers/connections",
    response_model=list[ProviderConnectionResponse],
)
def list_provider_connections(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProviderConnectionResponse]:
    connections = db.scalars(
        select(ProviderConnection)
        .where(ProviderConnection.user_id == current_user.id)
        .order_by(ProviderConnection.created_at.desc())
    )
    return [
        _connection_response(db, connection)
        for connection in connections
    ]


@router.post(
    "/api/providers/demo-sandbox/connect",
    response_model=ProviderSyncResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def connect_demo_sandbox(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProviderSyncResponse:
    try:
        connection, result = connect_demo_provider(db, user_id=current_user.id)
    except ProviderAlreadyConnectedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from None
    return ProviderSyncResponse(
        connection=_connection_response(db, connection),
        imported_count=result.imported_count,
        duplicate_count=result.duplicate_count,
    )


@router.post(
    "/api/providers/connections/{connection_id}/refresh",
    response_model=ProviderSyncResponse,
    dependencies=protected_mutation,
)
def refresh_provider_connection(
    connection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    setu: SetuSandboxProvider = Depends(setu_provider),
) -> ProviderSyncResponse:
    connection = _owned_demo_connection(
        db, user_id=current_user.id, connection_id=connection_id
    )
    if connection.provider_id == SETU_PROVIDER_ID:
        try:
            result = setu.sync(db, connection=connection)
            db.commit()
        except (SetuAPIError, SetuConfigError, ProviderSessionError) as error:
            db.commit()  # keep the consent status we learned
            raise _setu_error(error) from None
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Provider data could not be refreshed without a conflict.",
            ) from None
        db.refresh(connection)
        return ProviderSyncResponse(
            connection=_connection_response(db, connection),
            imported_count=result.imported_count,
            duplicate_count=result.duplicate_count,
        )
    try:
        result = refresh_demo_provider(
            db,
            user_id=current_user.id,
            connection=connection,
        )
    except ProviderSessionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Provider data could not be refreshed without a conflict.",
        ) from None
    return ProviderSyncResponse(
        connection=_connection_response(db, connection),
        imported_count=result.imported_count,
        duplicate_count=result.duplicate_count,
    )


@router.post(
    "/api/providers/connections/{connection_id}/disconnect",
    response_model=ProviderConnectionResponse,
    dependencies=protected_mutation,
)
def disconnect_provider_connection(
    connection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    setu: SetuSandboxProvider = Depends(setu_provider),
) -> ProviderConnectionResponse:
    connection = _owned_demo_connection(
        db, user_id=current_user.id, connection_id=connection_id
    )
    if connection.provider_id == SETU_PROVIDER_ID:
        if connection.status != "disconnected":
            setu.disconnect_provider(db=db, session=setu.session_for(connection))
            db.commit()
        db.refresh(connection)
        return _connection_response(db, connection)
    disconnect_demo_provider(
        db,
        user_id=current_user.id,
        connection=connection,
    )
    return _connection_response(db, connection)


@router.post(
    "/api/providers/setu/consents",
    response_model=ProviderConnectionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_setu_consent(
    payload: SetuConsentRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    setu: SetuSandboxProvider = Depends(setu_provider),
) -> ProviderConnectionResponse:
    """Start a Setu sandbox consent. Open ``consent_url`` to approve it, then refresh."""
    try:
        session = setu.create_connection_session(
            db=db,
            user_id=current_user.id,
            request=ProviderSessionRequest(vua=payload.vua, months=payload.months),
        )
    except ProviderAlreadyConnectedError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except (SetuAPIError, SetuConfigError, ProviderSessionError) as error:
        db.rollback()
        raise _setu_error(error) from None
    db.commit()
    db.refresh(session.connection)
    return _connection_response(db, session.connection)
