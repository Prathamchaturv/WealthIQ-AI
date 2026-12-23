from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user, require_trusted_origin
from app.db.expressions import money_sum, zero_money
from app.db.session import get_db
from app.models import (
    Budget,
    FinancialAccount,
    RecurringBill,
    SavingsContribution,
    SavingsGoal,
    Transaction,
    User,
    UserCategory,
)
from app.schemas.finance import (
    AccountCreate,
    AccountDetailResponse,
    AccountResponse,
    AccountUpdate,
    CSVImportResponse,
    CSVInspectResponse,
    CSVRowIssue,
    CSVSampleRow,
    CSVTransactionPreview,
    CSVValidationResponse,
    CategoryCreate,
    CategoryResponse,
    CategorizationRequest,
    CategorizationSuggestion,
    DashboardSummary,
    DemoDataResponse,
    DemoDataStatus,
    Direction,
    TransactionCreate,
    TransactionCurrencyTotals,
    TransactionPageResponse,
    TransactionResponse,
    TransactionUpdate,
)
from app.services.csv_import import (
    MAX_CSV_BYTES,
    CSVInputError,
    CSVMapping,
    read_csv_document,
)
from app.services.categorization.feedback import record_feedback
from app.services.finance import (
    account_response,
    account_transaction_totals,
    dashboard_summary,
    get_transaction,
    transaction_fingerprint,
    transaction_response,
)
from app.services.categorization import (
    Categorizer,
    CategoryPrediction,
    apply_prediction,
    counterparty_key_for,
    ensure_default_categories,
    get_or_create_category,
    manual_prediction,
)
from app.services.providers.csv_import import CSVImportProvider
from app.services.providers.interface import ProviderSessionRequest
from app.services.demo_story import load_freelancer_story
from app.services.reminders import run_reminder_cycle

router = APIRouter(tags=["financial data"])
protected_mutation = [Depends(require_trusted_origin)]
DEMO_DATA_SOURCE = "demo_seed"


def _not_found(resource: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource} not found.")


def _owned_account(db: Session, *, user_id: UUID, account_id: UUID) -> FinancialAccount:
    account = db.scalar(
        select(FinancialAccount).where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user_id,
        )
    )
    if account is None:
        raise _not_found("Account")
    return account


def _owned_category(
    db: Session,
    *,
    user_id: UUID,
    category_id: UUID | None,
    direction: Direction,
) -> UserCategory | None:
    if category_id is None:
        return None
    category = db.scalar(
        select(UserCategory).where(
            UserCategory.id == category_id,
            UserCategory.user_id == user_id,
        )
    )
    if category is None:
        raise _not_found("Category")
    if category.category_type not in (direction, "both"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Category must be an {direction} category.",
        )
    return category


def _transaction_fingerprint(
    *,
    account_id: UUID,
    occurred_at: datetime,
    amount: Decimal,
    direction: str,
    description: str,
    merchant: str | None,
) -> str:
    return transaction_fingerprint(
        account_id=account_id,
        occurred_at=occurred_at,
        amount=amount,
        direction=direction,
        description=description,
        merchant=merchant,
    )


def _reject_duplicate(db: Session, *, user_id: UUID, fingerprint: str) -> None:
    exists = db.scalar(
        select(Transaction.id).where(
            Transaction.user_id == user_id,
            Transaction.fingerprint == fingerprint,
        )
    )
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical transaction already exists for this account and timestamp.",
        )


def _transaction_from_payload(
    db: Session,
    *,
    user_id: UUID,
    payload: TransactionCreate,
    source: str = "manual",
    categorizer: Categorizer | None = None,
) -> Transaction:
    account = _owned_account(db, user_id=user_id, account_id=payload.account_id)
    if not account.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Transactions cannot be added to an inactive account.",
        )
    if payload.category_id is not None:
        category = _owned_category(
            db,
            user_id=user_id,
            category_id=payload.category_id,
            direction=payload.direction,
        )
        prediction = manual_prediction(
            category, merchant=payload.merchant, description=payload.description
        )
    else:
        categorizer = categorizer or Categorizer(db, user_id=user_id)
        prediction = categorizer.predict(
            payload.merchant, payload.description, payload.direction
        )
        category = get_or_create_category(
            db,
            user_id=user_id,
            name=prediction.name,
            direction=payload.direction,
        )
    fingerprint = _transaction_fingerprint(
        account_id=account.id,
        occurred_at=payload.occurred_at,
        amount=payload.amount,
        direction=payload.direction,
        description=payload.description,
        merchant=payload.merchant,
    )
    _reject_duplicate(db, user_id=user_id, fingerprint=fingerprint)
    transaction = Transaction(
        user_id=user_id,
        financial_account_id=account.id,
        category_id=category.id if category else None,
        amount=payload.amount,
        currency=account.currency,
        direction=payload.direction,
        description=payload.description,
        merchant=payload.merchant,
        notes=payload.notes,
        source=source,
        is_recurring=payload.is_recurring,
        fingerprint=fingerprint,
        occurred_at=payload.occurred_at,
    )
    apply_prediction(transaction, prediction)
    return transaction


@router.get("/api/accounts", response_model=list[AccountResponse])
def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AccountResponse]:
    accounts = list(
        db.scalars(
            select(FinancialAccount)
            .where(FinancialAccount.user_id == current_user.id)
            .order_by(FinancialAccount.is_active.desc(), FinancialAccount.display_name)
        )
    )
    totals = account_transaction_totals(db, user_id=current_user.id)
    return [account_response(account, totals.get(account.id, {})) for account in accounts]


@router.post(
    "/api/accounts",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_account(
    payload: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = FinancialAccount(user_id=current_user.id, **payload.model_dump())
    db.add(account)
    db.commit()
    db.refresh(account)
    return account_response(account, {})


@router.get("/api/accounts/{account_id}", response_model=AccountDetailResponse)
def get_account(
    account_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountDetailResponse:
    account = _owned_account(db, user_id=current_user.id, account_id=account_id)
    totals = account_transaction_totals(db, user_id=current_user.id)
    transactions = list(
        db.scalars(
            select(Transaction)
            .options(
                joinedload(Transaction.financial_account),
                joinedload(Transaction.category),
            )
            .where(
                Transaction.user_id == current_user.id,
                Transaction.financial_account_id == account.id,
            )
            .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
            .limit(50)
        )
    )
    response = account_response(account, totals.get(account.id, {}))
    return AccountDetailResponse(
        **response.model_dump(),
        transactions=[transaction_response(transaction) for transaction in transactions],
    )


@router.patch(
    "/api/accounts/{account_id}",
    response_model=AccountResponse,
    dependencies=protected_mutation,
)
def update_account(
    account_id: UUID,
    payload: AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = _owned_account(db, user_id=current_user.id, account_id=account_id)
    changes = payload.model_dump(exclude_unset=True)
    if "currency" in changes and changes["currency"] != account.currency:
        has_transactions = db.scalar(
            select(Transaction.id)
            .where(
                Transaction.user_id == current_user.id,
                Transaction.financial_account_id == account.id,
            )
            .limit(1)
        )
        if has_transactions is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Currency cannot be changed after an account has transactions.",
            )
    for field, value in changes.items():
        setattr(account, field, value)
    db.commit()
    db.refresh(account)
    totals = account_transaction_totals(db, user_id=current_user.id)
    return account_response(account, totals.get(account.id, {}))


@router.delete(
    "/api/accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_account(
    account_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    account = _owned_account(db, user_id=current_user.id, account_id=account_id)
    db.delete(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account has transactions and cannot be deleted.",
        ) from None


@router.get("/api/categories", response_model=list[CategoryResponse])
def list_categories(
    category_type: Direction | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UserCategory]:
    ensure_default_categories(db, user_id=current_user.id)
    statement = select(UserCategory).where(UserCategory.user_id == current_user.id)
    if category_type:
        statement = statement.where(
            UserCategory.category_type.in_((category_type, "both"))
        )
    return list(db.scalars(statement.order_by(UserCategory.category_type, UserCategory.name)))


@router.post(
    "/api/categories",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserCategory:
    existing = db.scalar(
        select(UserCategory.id).where(
            UserCategory.user_id == current_user.id,
            func.lower(UserCategory.name) == payload.name.casefold(),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists.",
        )
    category = UserCategory(user_id=current_user.id, **payload.model_dump())
    db.add(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists.",
        ) from None
    db.refresh(category)
    return category


@router.post(
    "/api/categorization/predict",
    response_model=CategorizationSuggestion,
)
def categorize_transaction(
    payload: CategorizationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CategorizationSuggestion:
    prediction = Categorizer(db, user_id=current_user.id).predict(
        payload.merchant, payload.description, payload.direction
    )
    db.commit()  # keeps any LLM cache entry
    return CategorizationSuggestion(
        category_name=prediction.name,
        category_type=prediction.category_type,
        confidence=prediction.confidence,
        source=prediction.source,
        reason=prediction.reason,
        needs_review=prediction.needs_review,
        counterparty_key=prediction.counterparty_key,
        counterparty_name=prediction.counterparty_name,
        is_person=prediction.is_person,
    )


@router.get("/api/transactions", response_model=TransactionPageResponse)
def list_transactions(
    search: str | None = Query(default=None, max_length=120),
    account_id: UUID | None = None,
    category_id: UUID | None = None,
    direction: Direction | None = None,
    currency: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    date_from: date | None = None,
    date_to: date | None = None,
    sort_by: str = Query(default="date", pattern="^(date|amount)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    needs_review: bool | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionPageResponse:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The start date must be on or before the end date.",
        )

    predicates = [Transaction.user_id == current_user.id]
    if search:
        pattern = f"%{search.strip()}%"
        if search.strip():
            predicates.append(
                or_(
                    Transaction.description.ilike(pattern),
                    Transaction.merchant.ilike(pattern),
                    Transaction.notes.ilike(pattern),
                )
            )
    if account_id:
        predicates.append(Transaction.financial_account_id == account_id)
    if category_id:
        predicates.append(Transaction.category_id == category_id)
    if direction:
        predicates.append(Transaction.direction == direction)
    if currency:
        predicates.append(Transaction.currency == currency)
    if needs_review is not None:
        predicates.append(Transaction.needs_review.is_(needs_review))
    if date_from:
        predicates.append(
            Transaction.occurred_at >= datetime.combine(date_from, time.min, timezone.utc)
        )
    if date_to:
        predicates.append(
            Transaction.occurred_at
            < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc)
        )

    filtered = select(Transaction).where(*predicates)
    total = db.scalar(select(func.count()).select_from(filtered.subquery())) or 0
    totals_by_currency = db.execute(
        select(
            Transaction.currency,
            money_sum(
                case((Transaction.direction == "income", Transaction.amount), else_=zero_money())
            ),
            money_sum(
                case((Transaction.direction == "expense", Transaction.amount), else_=zero_money())
            ),
        )
        .where(*predicates)
        .group_by(Transaction.currency)
    ).all()
    currency_totals = [
        TransactionCurrencyTotals(
            currency=currency_code,
            income_total=Decimal(income_total),
            expense_total=Decimal(expense_total),
        )
        for currency_code, income_total, expense_total in totals_by_currency
    ]
    if currency:
        selected_totals = next(
            (row for row in currency_totals if row.currency == currency),
            None,
        )
    elif len(currency_totals) == 1:
        selected_totals = currency_totals[0]
    else:
        selected_totals = None
    ordering_column = (
        Transaction.occurred_at if sort_by == "date" else Transaction.amount
    )
    ordering = ordering_column.desc() if sort_order == "desc" else ordering_column.asc()
    rows = list(
        db.scalars(
            select(Transaction)
            .options(
                joinedload(Transaction.financial_account),
                joinedload(Transaction.category),
            )
            .where(*predicates)
            .order_by(ordering, Transaction.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return TransactionPageResponse(
        items=[transaction_response(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
        income_total=selected_totals.income_total if selected_totals else Decimal("0.00"),
        expense_total=selected_totals.expense_total if selected_totals else Decimal("0.00"),
        currency_totals=currency_totals,
    )


@router.post(
    "/api/transactions",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def create_transaction(
    payload: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    transaction = _transaction_from_payload(db, user_id=current_user.id, payload=payload)
    db.add(transaction)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical transaction already exists for this account and timestamp.",
        ) from None
    persisted = get_transaction(db, user_id=current_user.id, transaction_id=transaction.id)
    if persisted is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to load transaction.")
    return transaction_response(persisted)


@router.get("/api/transactions/{transaction_id}", response_model=TransactionResponse)
def get_transaction_detail(
    transaction_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    transaction = get_transaction(
        db, user_id=current_user.id, transaction_id=transaction_id
    )
    if transaction is None:
        raise _not_found("Transaction")
    return transaction_response(transaction)


@router.patch(
    "/api/transactions/{transaction_id}",
    response_model=TransactionResponse,
    dependencies=protected_mutation,
)
def update_transaction(
    transaction_id: UUID,
    payload: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    transaction = get_transaction(
        db, user_id=current_user.id, transaction_id=transaction_id
    )
    if transaction is None:
        raise _not_found("Transaction")
    changes = payload.model_dump(exclude_unset=True)
    account_id = changes.get("account_id", transaction.financial_account_id)
    if account_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A transaction must belong to an account.",
        )
    account = _owned_account(db, user_id=current_user.id, account_id=account_id)
    if not account.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Transactions cannot be assigned to an inactive account.",
        )
    direction = changes.get("direction", transaction.direction)
    category_id_provided = "category_id" in changes
    category_id = changes.get("category_id", transaction.category_id)
    if category_id_provided and category_id is not None:
        category = _owned_category(
            db,
            user_id=current_user.id,
            category_id=category_id,
            direction=direction,
        )
        prediction: CategoryPrediction | None = (
            manual_prediction(
                category,
                merchant=changes.get("merchant", transaction.merchant),
                description=changes.get("description", transaction.description),
            )
            if category.id != transaction.category_id or transaction.needs_review
            else None
        )
    elif category_id_provided or direction != transaction.direction:
        prediction = Categorizer(db, user_id=current_user.id).predict(
            changes.get("merchant", transaction.merchant),
            changes.get("description", transaction.description),
            direction,
        )
        category = get_or_create_category(
            db,
            user_id=current_user.id,
            name=prediction.name,
            direction=direction,
        )
    else:
        category = _owned_category(
            db,
            user_id=current_user.id,
            category_id=category_id,
            direction=direction,
        )
        prediction = None
    updated = {
        "account_id": account.id,
        "amount": changes.get("amount", transaction.amount),
        "direction": direction,
        "description": changes.get("description", transaction.description),
        "merchant": changes.get("merchant", transaction.merchant),
        "occurred_at": changes.get("occurred_at", transaction.occurred_at),
    }
    fingerprint = _transaction_fingerprint(**updated)
    duplicate = db.scalar(
        select(Transaction.id).where(
            Transaction.user_id == current_user.id,
            Transaction.fingerprint == fingerprint,
            Transaction.id != transaction.id,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical transaction already exists for this account and timestamp.",
        )
    if prediction is not None and prediction.source == "manual" and category is not None:
        record_feedback(db, transaction, chosen_category=category.name, context="edit")
    transaction.financial_account_id = account.id
    transaction.category_id = category.id if category else None
    if prediction is not None:
        apply_prediction(transaction, prediction)
    else:
        transaction.counterparty_key = counterparty_key_for(
            updated["merchant"], updated["description"]
        )
    transaction.currency = account.currency
    transaction.fingerprint = fingerprint
    for field in ("amount", "direction", "description", "merchant", "notes", "is_recurring", "occurred_at"):
        if field in changes:
            setattr(transaction, field, changes[field])
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical transaction already exists for this account and timestamp.",
        ) from None
    persisted = get_transaction(db, user_id=current_user.id, transaction_id=transaction.id)
    if persisted is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to load transaction.")
    return transaction_response(persisted)


@router.delete(
    "/api/transactions/{transaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_transaction(
    transaction_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    transaction = get_transaction(
        db, user_id=current_user.id, transaction_id=transaction_id
    )
    if transaction is None:
        raise _not_found("Transaction")
    db.delete(transaction)
    db.commit()


def _mapping(
    *,
    date_column: str,
    description_column: str,
    amount_column: str | None,
    account_id: UUID,
    type_column: str | None,
    debit_column: str | None,
    credit_column: str | None,
    merchant_column: str | None,
    category_column: str | None,
    notes_column: str | None,
    recurring_column: str | None,
    date_order: Literal["auto", "day_first", "month_first", "iso"],
) -> CSVMapping:
    return CSVMapping(
        date_column=date_column,
        description_column=description_column,
        amount_column=amount_column,
        account_id=account_id,
        type_column=type_column or None,
        debit_column=debit_column or None,
        credit_column=credit_column or None,
        merchant_column=merchant_column or None,
        category_column=category_column or None,
        notes_column=notes_column or None,
        recurring_column=recurring_column or None,
        date_order=date_order,
    )


def _read_upload(upload: UploadFile) -> bytes:
    content = upload.file.read(MAX_CSV_BYTES + 1)
    try:
        return content
    finally:
        upload.file.close()


def _load_csv(content: bytes):
    try:
        return read_csv_document(content)
    except CSVInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None


@router.post(
    "/api/transactions/import/inspect",
    response_model=CSVInspectResponse,
)
def inspect_csv(
    file: Annotated[UploadFile, File()],
    current_user: User = Depends(get_current_user),
) -> CSVInspectResponse:
    del current_user
    if file.filename and not file.filename.casefold().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Upload a .csv file.",
        )
    document = _load_csv(_read_upload(file))
    return CSVInspectResponse(
        columns=document.columns,
        sample_rows=[
            CSVSampleRow(row_number=row.row_number, values=row.values)
            for row in document.rows[:5]
        ],
        row_count=len(document.rows),
        delimiter=document.delimiter,
    )


def _csv_form_mapping(
    date_column: str = Form(...),
    description_column: str = Form(...),
    amount_column: str | None = Form(default=None),
    account_id: UUID = Form(...),
    type_column: str | None = Form(default=None),
    debit_column: str | None = Form(default=None),
    credit_column: str | None = Form(default=None),
    merchant_column: str | None = Form(default=None),
    category_column: str | None = Form(default=None),
    notes_column: str | None = Form(default=None),
    recurring_column: str | None = Form(default=None),
    date_order: Literal["auto", "day_first", "month_first", "iso"] = Form(default="auto"),
) -> CSVMapping:
    return _mapping(
        date_column=date_column,
        description_column=description_column,
        amount_column=amount_column,
        account_id=account_id,
        type_column=type_column,
        debit_column=debit_column,
        credit_column=credit_column,
        merchant_column=merchant_column,
        category_column=category_column,
        notes_column=notes_column,
        recurring_column=recurring_column,
        date_order=date_order,
    )


def _validate_csv_for_user(
    *,
    content: bytes,
    mapping: CSVMapping,
    user_id: UUID,
    db: Session,
    refresh: bool = False,
):
    try:
        provider = CSVImportProvider()
        session = provider.create_connection_session(
            db=db,
            user_id=user_id,
            request=ProviderSessionRequest(content=content, mapping=mapping),
        )
    except CSVInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    try:
        mapped_accounts = provider.fetch_accounts(db=db, session=session)
        if not mapped_accounts:
            _owned_account(db, user_id=user_id, account_id=mapping.account_id)
        account = _owned_account(db, user_id=user_id, account_id=mapping.account_id)
        if not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="CSV transactions cannot be imported into an inactive account.",
            )
        document = session.document
        if document is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The CSV import session expired before it could be read.",
            )
        parsed_rows = (
            provider.refresh_transaction_data(session=session)
            if refresh
            else provider.fetch_transactions(session=session)
        )
        invalid_rows = list(session.invalid_rows)
    except CSVInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    finally:
        provider.disconnect_provider(db=db, session=session)

    existing = set(
        db.scalars(
            select(Transaction.fingerprint).where(
                Transaction.user_id == user_id,
                Transaction.fingerprint.is_not(None),
            )
        )
    )
    seen = set(existing)
    category_types = {
        name.casefold(): category_type
        for name, category_type in db.execute(
            select(UserCategory.name, UserCategory.category_type).where(
                UserCategory.user_id == user_id
            )
        )
    }
    unique_rows = []
    duplicate_rows: list[CSVRowIssue] = []
    for row in parsed_rows:
        if row.fingerprint in seen:
            duplicate_rows.append(
                CSVRowIssue(
                    row_number=row.row_number,
                    reason="This transaction already exists or repeats another row in this file.",
                    values=row.values,
                )
            )
            continue
        if row.category:
            category_type = category_types.get(row.category.casefold())
            if category_type is not None and category_type not in (row.direction, "both"):
                invalid_rows.append(
                    CSVRowIssue(
                        row_number=row.row_number,
                        reason=f"Category '{row.category}' is not an {row.direction} category.",
                        values=row.values,
                    )
                )
                continue
            category_types[row.category.casefold()] = row.direction
        seen.add(row.fingerprint)
        unique_rows.append(row)
    return document, unique_rows, duplicate_rows, invalid_rows


def _csv_preview(row) -> CSVTransactionPreview:
    return CSVTransactionPreview(
        row_number=row.row_number,
        occurred_at=row.occurred_at,
        description=row.description,
        merchant=row.merchant,
        amount=row.amount,
        direction=row.direction,
        category=row.category,
        notes=row.notes,
    )


@router.post(
    "/api/transactions/import/validate",
    response_model=CSVValidationResponse,
)
def validate_csv(
    file: Annotated[UploadFile, File()],
    mapping: Annotated[CSVMapping, Depends(_csv_form_mapping)],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CSVValidationResponse:
    content = _read_upload(file)
    document, valid_rows, duplicates, invalid_rows = _validate_csv_for_user(
        content=content, mapping=mapping, user_id=current_user.id, db=db
    )
    return CSVValidationResponse(
        row_count=len(document.rows),
        valid_count=len(valid_rows),
        duplicate_count=len(duplicates),
        invalid_count=len(invalid_rows),
        valid_preview=[_csv_preview(row) for row in valid_rows[:100]],
        duplicate_rows=duplicates,
        invalid_rows=invalid_rows,
    )


def _get_or_create_import_category(
    db: Session, *, user_id: UUID, name: str | None, direction: str
) -> UserCategory | None:
    if not name:
        return None
    category = db.scalar(
        select(UserCategory).where(
            UserCategory.user_id == user_id,
            func.lower(UserCategory.name) == name.casefold(),
        )
    )
    if category is not None:
        if category.category_type not in (direction, "both"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Category '{name}' is not an {direction} category.",
            )
        return category
    category = UserCategory(
        user_id=user_id,
        name=name,
        category_type=direction,
    )
    db.add(category)
    db.flush()
    return category


@router.post(
    "/api/transactions/import/commit",
    response_model=CSVImportResponse,
    dependencies=protected_mutation,
)
def commit_csv_import(
    file: Annotated[UploadFile, File()],
    mapping: Annotated[CSVMapping, Depends(_csv_form_mapping)],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CSVImportResponse:
    content = _read_upload(file)
    _, valid_rows, duplicates, invalid_rows = _validate_csv_for_user(
        content=content,
        mapping=mapping,
        user_id=current_user.id,
        db=db,
        refresh=True,
    )
    account = _owned_account(db, user_id=current_user.id, account_id=mapping.account_id)
    categorizer = Categorizer(db, user_id=current_user.id)
    try:
        for row in valid_rows:
            if row.category:
                category = _get_or_create_import_category(
                    db,
                    user_id=current_user.id,
                    name=row.category,
                    direction=row.direction,
                )
                prediction = manual_prediction(
                    category, merchant=row.merchant, description=row.description
                )
            else:
                prediction = categorizer.predict(row.merchant, row.description, row.direction)
                category = get_or_create_category(
                    db,
                    user_id=current_user.id,
                    name=prediction.name,
                    direction=row.direction,
                )
            imported = Transaction(
                user_id=current_user.id,
                financial_account_id=account.id,
                category_id=category.id if category else None,
                amount=row.amount,
                currency=account.currency,
                direction=row.direction,
                description=row.description,
                merchant=row.merchant,
                notes=row.notes,
                source="csv",
                is_recurring=row.is_recurring,
                fingerprint=row.fingerprint,
                occurred_at=row.occurred_at,
            )
            apply_prediction(imported, prediction)
            db.add(imported)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The CSV import conflicted with another transaction. Validate the file again before importing.",
        ) from None
    return CSVImportResponse(
        imported_count=len(valid_rows),
        duplicate_count=len(duplicates),
        invalid_count=len(invalid_rows),
    )


@router.get("/api/dashboard/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    currency: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    date_from: date | None = None,
    date_to: date | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The start date must be on or before the end date.",
        )
    if (date_from is None) != (date_to is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide both date_from and date_to.",
        )
    if date_from and date_to:
        if (date_to - date_from).days > 730:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The dashboard date range cannot exceed 730 days.",
            )
        if date_to > datetime.now(timezone.utc).date() + timedelta(days=1):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The dashboard end date cannot be in the future.",
            )
    summary = dashboard_summary(
        db,
        user_id=current_user.id,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
    )
    if currency is not None and currency not in summary.currencies:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This currency is not present in your financial data.",
        )
    return summary


def _month_start(months_ago: int) -> datetime:
    today = datetime.now(timezone.utc).date()
    month_number = today.year * 12 + today.month - 1 - months_ago
    year, month = divmod(month_number, 12)
    return datetime(year, month + 1, 1, tzinfo=timezone.utc)


def _demo_transactions(account_id: UUID) -> list[dict[str, object]]:
    specs: list[tuple[int, int, str, str, Decimal, str, str | None]] = [
        (0, 1, "Monthly salary", "income", Decimal("92000.00"), "Salary", "Acme Technologies"),
        (0, 3, "Apartment rent", "expense", Decimal("24500.00"), "Housing", "Maple Residency"),
        (0, 5, "Groceries", "expense", Decimal("4300.00"), "Groceries", "Fresh Market"),
        (0, 8, "Electricity bill", "expense", Decimal("1850.00"), "Utilities", "City Power"),
        (0, 11, "Restaurant", "expense", Decimal("1650.00"), "Food & Dining", "Olive Kitchen"),
        (0, 15, "Freelance project", "income", Decimal("12000.00"), "Freelance Income", "Independent"),
        (0, 18, "Internet subscription", "expense", Decimal("999.00"), "Utilities", "FiberNet"),
        (0, 20, "Music subscription", "expense", Decimal("299.00"), "Subscriptions", "Soundwave"),
        (0, 22, "Fuel", "expense", Decimal("2400.00"), "Transportation", "Metro Fuel"),
        (1, 1, "Monthly salary", "income", Decimal("92000.00"), "Salary", "Acme Technologies"),
        (1, 3, "Apartment rent", "expense", Decimal("24500.00"), "Housing", "Maple Residency"),
        (1, 5, "Groceries", "expense", Decimal("5100.00"), "Groceries", "Fresh Market"),
        (1, 8, "Electricity bill", "expense", Decimal("2100.00"), "Utilities", "City Power"),
        (1, 13, "Dining out", "expense", Decimal("2800.00"), "Food & Dining", "Copper Table"),
        (1, 20, "Train tickets", "expense", Decimal("3200.00"), "Transportation", "Rail Connect"),
        (2, 1, "Monthly salary", "income", Decimal("90000.00"), "Salary", "Acme Technologies"),
        (2, 3, "Apartment rent", "expense", Decimal("24500.00"), "Housing", "Maple Residency"),
        (2, 7, "Groceries", "expense", Decimal("4700.00"), "Groceries", "Fresh Market"),
        (2, 14, "Health insurance", "expense", Decimal("4100.00"), "Healthcare", "SecureLife"),
        (3, 1, "Monthly salary", "income", Decimal("90000.00"), "Salary", "Acme Technologies"),
        (3, 3, "Apartment rent", "expense", Decimal("24500.00"), "Housing", "Maple Residency"),
        (3, 9, "Groceries", "expense", Decimal("3900.00"), "Groceries", "Fresh Market"),
        (4, 1, "Monthly salary", "income", Decimal("88000.00"), "Salary", "Acme Technologies"),
        (4, 3, "Apartment rent", "expense", Decimal("24000.00"), "Housing", "Maple Residency"),
        (5, 1, "Monthly salary", "income", Decimal("88000.00"), "Salary", "Acme Technologies"),
        (5, 3, "Apartment rent", "expense", Decimal("24000.00"), "Housing", "Maple Residency"),
    ]
    transactions: list[dict[str, object]] = []
    for months_ago, day, description, direction, amount, category_name, merchant in specs:
        month_start = _month_start(months_ago)
        day = min(day, monthrange(month_start.year, month_start.month)[1])
        occurred_at = datetime(
            month_start.year, month_start.month, day, 9, 0, tzinfo=timezone.utc
        )
        transactions.append(
            {
                "account_id": account_id,
                "occurred_at": occurred_at,
                "amount": amount,
                "direction": direction,
                "description": description,
                "merchant": merchant,
                "category_name": category_name,
            }
        )
    return transactions


@router.get("/api/demo-data/status", response_model=DemoDataStatus)
def get_demo_data_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DemoDataStatus:
    account_exists = db.scalar(
        select(FinancialAccount.id)
        .where(FinancialAccount.user_id == current_user.id)
        .limit(1)
    )
    transaction_sources = set(
        db.scalars(
            select(Transaction.source).where(Transaction.user_id == current_user.id)
        )
    )
    legacy_demo_account_ids = select(FinancialAccount.id).where(
        FinancialAccount.user_id == current_user.id,
        FinancialAccount.provider_connection_id.is_(None),
        FinancialAccount.display_name.in_(("Everyday Savings", "Travel Card")),
    )
    demo_loaded = db.scalar(
        select(Transaction.id)
        .where(
            Transaction.user_id == current_user.id,
            or_(
                Transaction.source == DEMO_DATA_SOURCE,
                and_(
                    Transaction.source == "demo",
                    Transaction.financial_account_id.in_(legacy_demo_account_ids),
                ),
            ),
        )
        .limit(1)
    ) is not None
    return DemoDataStatus(
        eligible=demo_loaded or (account_exists is None and not transaction_sources),
        demo_data_loaded=demo_loaded,
    )


@router.post(
    "/api/demo-data",
    response_model=DemoDataResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=protected_mutation,
)
def load_demo_data(
    scenario: Literal["default", "freelancer"] = Query(default="default"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DemoDataResponse:
    status_response = get_demo_data_status(current_user=current_user, db=db)
    if status_response.demo_data_loaded:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Demo data has already been loaded for this account.",
        )
    if not status_response.eligible:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Demo data can only be loaded before you add real accounts or transactions.",
        )

    if scenario == "freelancer":
        counts = load_freelancer_story(db, user_id=current_user.id)
        db.commit()
        notification_count = run_reminder_cycle(db, user_id=current_user.id)
        return DemoDataResponse(**counts, notification_count=notification_count)

    account = FinancialAccount(
        user_id=current_user.id,
        display_name="Everyday Savings",
        institution_name="Demo Bank",
        account_type="savings",
        currency="INR",
        opening_balance=Decimal("125000.00"),
    )
    card = FinancialAccount(
        user_id=current_user.id,
        display_name="Travel Card",
        institution_name="Demo Card",
        account_type="credit_card",
        currency="INR",
        opening_balance=Decimal("6800.00"),
    )
    db.add_all([account, card])
    db.flush()

    account_id = account.id
    card_id = card.id
    transactions = _demo_transactions(account_id)
    transactions.extend(
        [
            {
                "account_id": card_id,
                "occurred_at": datetime.now(timezone.utc).replace(day=12, hour=12, minute=0, second=0, microsecond=0),
                "amount": Decimal("2850.00"),
                "direction": "expense",
                "description": "Home supplies",
                "merchant": "Urban Living",
                "category_name": "Shopping",
            },
            {
                "account_id": card_id,
                "occurred_at": datetime.now(timezone.utc).replace(day=16, hour=18, minute=0, second=0, microsecond=0),
                "amount": Decimal("1200.00"),
                "direction": "expense",
                "description": "Dinner",
                "merchant": "Olive Kitchen",
                "category_name": "Food & Dining",
            },
        ]
    )
    existing_categories = {
        category.name: category
        for category in db.scalars(
            select(UserCategory).where(UserCategory.user_id == current_user.id)
        )
    }
    categories: dict[tuple[str, str], UserCategory] = {}
    for transaction_data in transactions:
        category_name = str(transaction_data.pop("category_name"))
        direction = str(transaction_data["direction"])
        key = (category_name, direction)
        category = existing_categories.get(category_name)
        if category is None:
            category = UserCategory(
                user_id=current_user.id,
                name=category_name,
                category_type=direction,
            )
            existing_categories[category_name] = category
            db.add(category)
            db.flush()
        categories[key] = category
        transaction_data["category_id"] = category.id
        transaction_data["user_id"] = current_user.id
        transaction_data["financial_account_id"] = transaction_data.pop("account_id")
        transaction_data["currency"] = "INR"
        transaction_data["source"] = DEMO_DATA_SOURCE
        transaction_data["is_recurring"] = False
        transaction_data["categorization_source"] = "demo"
        transaction_data["categorization_confidence"] = None
        transaction_data["fingerprint"] = _transaction_fingerprint(
            account_id=transaction_data["financial_account_id"],
            occurred_at=transaction_data["occurred_at"],
            amount=transaction_data["amount"],
            direction=direction,
            description=transaction_data["description"],
            merchant=transaction_data["merchant"],
        )
        db.add(Transaction(**transaction_data))

    today = datetime.now(timezone.utc).date()
    month_start = today.replace(day=1)
    month_end = (
        date(month_start.year + 1, 1, 1)
        if month_start.month == 12
        else date(month_start.year, month_start.month + 1, 1)
    )
    budget_limits = (
        ("Food & Dining", Decimal("3500.00")),
        ("Groceries", Decimal("5000.00")),
        ("Transportation", Decimal("4000.00")),
    )
    for category_name, amount in budget_limits:
        category = categories[(category_name, "expense")]
        db.add(
            Budget(
                user_id=current_user.id,
                category_id=category.id,
                name=category.name,
                amount=amount,
                currency="INR",
                period_start=month_start,
                period_end=month_end,
            )
        )

    db.add_all(
        [
            RecurringBill(
                user_id=current_user.id,
                category_id=categories[("Subscriptions", "expense")].id,
                name="FiberNet broadband",
                amount=Decimal("999.00"),
                currency="INR",
                frequency="monthly",
                due_date=today + timedelta(days=2),
                is_active=True,
            ),
            RecurringBill(
                user_id=current_user.id,
                category_id=categories[("Utilities", "expense")].id,
                name="City Power",
                amount=Decimal("1850.00"),
                currency="INR",
                frequency="monthly",
                due_date=today + timedelta(days=8),
                is_active=True,
            ),
        ]
    )

    goal = SavingsGoal(
        user_id=current_user.id,
        name="Emergency fund",
        target_amount=Decimal("200000.00"),
        currency="INR",
        target_date=today + timedelta(days=180),
    )
    db.add(goal)
    db.flush()
    db.add_all(
        [
            SavingsContribution(
                user_id=current_user.id,
                goal_id=goal.id,
                amount=Decimal("30000.00"),
                note="Demo contribution from last month",
                contributed_at=datetime.now(timezone.utc) - timedelta(days=45),
            ),
            SavingsContribution(
                user_id=current_user.id,
                goal_id=goal.id,
                amount=Decimal("25000.00"),
                note="Demo contribution this month",
                contributed_at=datetime.now(timezone.utc) - timedelta(days=15),
            ),
        ]
    )

    notification_count = run_reminder_cycle(db, user_id=current_user.id)
    return DemoDataResponse(
        account_count=2,
        transaction_count=len(transactions),
        budget_count=len(budget_limits),
        bill_count=2,
        goal_count=1,
        notification_count=notification_count,
    )


__all__ = ["router"]
