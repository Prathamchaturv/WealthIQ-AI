from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_user, require_trusted_origin
from app.core.config import get_settings
from app.db.session import get_db
from app.models import CategorizationFeedback, CounterpartyTag, Transaction, User, UserCategory
from app.schemas.categorization import (
    AccuracyResponse,
    CategoryChoice,
    PeopleResponse,
    PersonSuggestion,
    PersonTagCreate,
    PersonTagResponse,
    PersonTagResult,
    ReviewAccept,
    ReviewAcceptResponse,
    ReviewItem,
    ReviewQueueResponse,
    ReviewResolution,
    ReviewResolutionResponse,
    SpotCheckResponse,
)
from app.services.categorization import (
    FRIENDS_AND_FAMILY,
    Categorizer,
    apply_prediction,
    ensure_default_categories,
    get_or_create_category,
    manual_prediction,
)
from app.services.categorization.cleaner import clean_transaction
from app.services.categorization.feedback import (
    PREDICTED_SOURCES,
    accuracy_report,
    apply_to_group,
    record_feedback,
)
from app.services.categorization.knowledge import default_knowledge
from app.services.categorization.people import person_signal
from app.services.categorization.text import normalize_text
from app.services.finance import get_transaction, transaction_response

router = APIRouter(tags=["categorization"])
protected_mutation = [Depends(require_trusted_origin)]
_MAX_QUEUE_SCAN = 2000


def _not_found(resource: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource} not found.")


def _owned_category(db: Session, *, user_id: UUID, category_id: UUID) -> UserCategory:
    category = db.scalar(
        select(UserCategory).where(UserCategory.id == category_id, UserCategory.user_id == user_id)
    )
    if category is None:
        raise _not_found("Category")
    return category


def _tag_response(tag: CounterpartyTag) -> PersonTagResponse:
    return PersonTagResponse(
        id=tag.id,
        counterparty_key=tag.counterparty_key,
        display_name=tag.display_name,
        relationship=tag.relation,
        category_id=tag.category_id,
        category_name=tag.category.name if tag.category else None,
        created_at=tag.created_at
        if tag.created_at.tzinfo
        else tag.created_at.replace(tzinfo=timezone.utc),
    )


def _review_items(
    db: Session,
    *,
    user_id: UUID,
    transactions: list[Transaction],
    group_sizes: dict[UUID, int] | None = None,
) -> list[ReviewItem]:
    knowledge = default_knowledge()
    categorizer = Categorizer(db, user_id=user_id, knowledge=knowledge, use_llm=False)
    # Suggestions can name any built-in category, so make sure the user has them all.
    category_ids = {
        (category.name, category.category_type): category.id
        for category in ensure_default_categories(db, user_id=user_id)
    }
    items: list[ReviewItem] = []
    for transaction in transactions:
        cleaned = clean_transaction(
            transaction.merchant,
            transaction.description,
            protected_tokens=knowledge.protected_tokens,
        )
        current = transaction.category.name if transaction.category else None
        alternatives = [
            CategoryChoice(
                category_id=category_ids.get((name, transaction.direction))
                or category_ids.get((name, "both")),
                category_name=name,
                confidence=Decimal(str(round(confidence, 4))),
            )
            for name, confidence in categorizer.suggestions(
                transaction.merchant, transaction.description, transaction.direction
            )
            if name != current
        ]
        items.append(
            ReviewItem(
                transaction=transaction_response(transaction),
                counterparty_name=cleaned.display_name or None,
                is_person=person_signal(cleaned, knowledge) is not None,
                group_size=(group_sizes or {}).get(transaction.id, 1),
                alternatives=alternatives,
            )
        )
    return items


@router.get("/api/categorization/review", response_model=ReviewQueueResponse)
def review_queue(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    grouped: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewQueueResponse:
    """Transactions waiting for review. Grouped, one item stands for every waiting
    transaction from the same payee and direction, since one answer covers them all."""
    predicates = (Transaction.user_id == current_user.id, Transaction.needs_review.is_(True))
    total = db.scalar(select(func.count()).select_from(Transaction).where(*predicates)) or 0
    rows = db.execute(
        select(Transaction.id, Transaction.counterparty_key, Transaction.direction)
        .where(*predicates)
        .order_by(Transaction.occurred_at.desc(), Transaction.id)
        .limit(_MAX_QUEUE_SCAN)
    ).all()
    representatives: list[UUID] = []
    group_sizes: dict[UUID, int] = {}
    first_of_group: dict[tuple[str, str], UUID] = {}
    for transaction_id, key, direction in rows:
        group = (key, direction) if grouped and key else None
        if group is not None and group in first_of_group:
            group_sizes[first_of_group[group]] += 1
            continue
        if group is not None:
            first_of_group[group] = transaction_id
        representatives.append(transaction_id)
        group_sizes[transaction_id] = 1
    page_ids = representatives[offset : offset + limit]
    by_id = {
        transaction.id: transaction
        for transaction in db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.financial_account), joinedload(Transaction.category))
            .where(Transaction.user_id == current_user.id, Transaction.id.in_(page_ids))
        )
    }
    items = _review_items(
        db,
        user_id=current_user.id,
        transactions=[by_id[transaction_id] for transaction_id in page_ids if transaction_id in by_id],
        group_sizes=group_sizes,
    )
    return ReviewQueueResponse(
        total=total,
        group_total=len(representatives),
        threshold=get_settings().categorization_review_threshold,
        items=items,
    )


@router.post(
    "/api/categorization/review/{transaction_id}/resolve",
    response_model=ReviewResolutionResponse,
    dependencies=protected_mutation,
)
def resolve_review(
    transaction_id: UUID,
    payload: ReviewResolution,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewResolutionResponse:
    transaction = get_transaction(db, user_id=current_user.id, transaction_id=transaction_id)
    if transaction is None:
        raise _not_found("Transaction")
    category = _owned_category(db, user_id=current_user.id, category_id=payload.category_id)
    if category.category_type not in (transaction.direction, "both"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Category must be an {transaction.direction} category.",
        )
    record_feedback(db, transaction, chosen_category=category.name, context=payload.context)
    transaction.category_id = category.id
    apply_prediction(
        transaction,
        manual_prediction(
            category, merchant=transaction.merchant, description=transaction.description
        ),
    )
    also_updated = (
        apply_to_group(db, user_id=current_user.id, transaction=transaction, category=category)
        if payload.remember
        else 0
    )
    db.commit()
    persisted = get_transaction(db, user_id=current_user.id, transaction_id=transaction.id)
    if persisted is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to load transaction.")
    return ReviewResolutionResponse(
        transaction=transaction_response(persisted), also_updated=also_updated
    )


@router.post(
    "/api/categorization/review/accept",
    response_model=ReviewAcceptResponse,
    dependencies=protected_mutation,
)
def accept_guesses(
    payload: ReviewAccept,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewAcceptResponse:
    """Confirm the categorizer's current guess for each listed transaction."""
    transactions = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == current_user.id,
                Transaction.id.in_(set(payload.transaction_ids)),
            )
        )
    )
    accepted: list[tuple[Transaction, UserCategory]] = []
    for transaction in transactions:
        category = transaction.category
        if category is None or category.category_type not in (transaction.direction, "both"):
            continue
        record_feedback(db, transaction, chosen_category=category.name, context=payload.context)
        prediction = manual_prediction(
            category, merchant=transaction.merchant, description=transaction.description
        )
        apply_prediction(transaction, replace(prediction, reason="You confirmed this category."))
        accepted.append((transaction, category))
    # Groups are applied after every listed transaction is recorded, so a listed
    # transaction is never counted as a remembered one.
    also_updated = 0
    if payload.remember:
        for transaction, category in accepted:
            also_updated += apply_to_group(
                db, user_id=current_user.id, transaction=transaction, category=category
            )
    db.commit()
    return ReviewAcceptResponse(
        accepted=len(accepted),
        skipped=len(set(payload.transaction_ids)) - len(accepted),
        also_updated=also_updated,
    )


@router.get("/api/categorization/spot-check", response_model=SpotCheckResponse)
def spot_check(
    size: int = Query(default=10, ge=1, le=25),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SpotCheckResponse:
    """A random sample of auto-categorized transactions the user has not checked yet.

    Checking a random sample is the only unbiased way to estimate accuracy: the review
    queue holds the uncertain ones, and edits are the ones the user noticed were wrong.
    """
    checked = select(CategorizationFeedback.transaction_id).where(
        CategorizationFeedback.user_id == current_user.id,
        CategorizationFeedback.transaction_id.is_not(None),
    )
    already_checked = db.scalar(
        select(func.count()).select_from(CategorizationFeedback).where(
            CategorizationFeedback.user_id == current_user.id,
            CategorizationFeedback.context == "spot_check",
        )
    ) or 0
    transactions = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.financial_account), joinedload(Transaction.category))
            .where(
                Transaction.user_id == current_user.id,
                Transaction.needs_review.is_(False),
                Transaction.categorization_source.in_(PREDICTED_SOURCES),
                Transaction.id.not_in(checked),
            )
            .order_by(func.random())
            .limit(size)
        )
    )
    return SpotCheckResponse(
        items=_review_items(db, user_id=current_user.id, transactions=transactions),
        already_checked=already_checked,
    )


@router.get("/api/categorization/accuracy", response_model=AccuracyResponse)
def categorization_accuracy(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccuracyResponse:
    return AccuracyResponse.model_validate(accuracy_report(db, user_id=current_user.id))


@router.get("/api/people", response_model=PeopleResponse)
def list_people(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PeopleResponse:
    tags = list(
        db.scalars(
            select(CounterpartyTag)
            .options(joinedload(CounterpartyTag.category))
            .where(CounterpartyTag.user_id == current_user.id)
            .order_by(CounterpartyTag.display_name)
        )
    )
    tagged_keys = {tag.counterparty_key for tag in tags}
    rows = db.execute(
        select(
            Transaction.counterparty_key,
            func.count(Transaction.id),
            func.max(Transaction.occurred_at),
        )
        .outerjoin(UserCategory, UserCategory.id == Transaction.category_id)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.counterparty_key.is_not(None),
            # A low-confidence guess of Friends & Family is not evidence of a person;
            # people in the review queue get their own "Who is this?" prompt there.
            Transaction.needs_review.is_(False),
            or_(
                Transaction.categorization_source == "person_rule",
                UserCategory.name == FRIENDS_AND_FAMILY,
            ),
        )
        .group_by(Transaction.counterparty_key)
        .order_by(func.count(Transaction.id).desc(), Transaction.counterparty_key)
        .limit(100)
    )
    suggestions = [
        PersonSuggestion(
            counterparty_key=key,
            display_name=key.title(),
            transaction_count=count,
            last_seen=last_seen if last_seen.tzinfo else last_seen.replace(tzinfo=timezone.utc),
        )
        for key, count, last_seen in rows
        if key not in tagged_keys
    ]
    return PeopleResponse(tagged=[_tag_response(tag) for tag in tags], suggestions=suggestions)


@router.post(
    "/api/people/tags",
    response_model=PersonTagResult,
    dependencies=protected_mutation,
)
def tag_person(
    payload: PersonTagCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonTagResult:
    ensure_default_categories(db, user_id=current_user.id)
    key = normalize_text(payload.counterparty_key)[:120]
    if not key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The person's name must contain letters or digits.",
        )
    category_id = None
    if payload.category_id is not None:
        category = _owned_category(db, user_id=current_user.id, category_id=payload.category_id)
        if category.category_type == "income":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Choose an expense category for a person.",
            )
        category_id = category.id
    tag = db.scalar(
        select(CounterpartyTag).where(
            CounterpartyTag.user_id == current_user.id,
            CounterpartyTag.counterparty_key == key,
        )
    )
    display_name = (payload.display_name or "").strip() or key.title()
    if tag is None:
        tag = CounterpartyTag(user_id=current_user.id, counterparty_key=key)
        db.add(tag)
    tag.display_name = display_name
    tag.relation = payload.relationship
    tag.category_id = category_id
    tag.updated_at = datetime.now(timezone.utc)
    db.flush()

    categorizer = Categorizer(db, user_id=current_user.id, use_llm=False)
    updated_count = 0
    for transaction in db.scalars(
        select(Transaction).where(
            Transaction.user_id == current_user.id,
            Transaction.counterparty_key == key,
            Transaction.categorization_source != "manual",
        )
    ):
        prediction = categorizer.predict(
            transaction.merchant, transaction.description, transaction.direction
        )
        category = get_or_create_category(
            db, user_id=current_user.id, name=prediction.name, direction=transaction.direction
        )
        transaction.category_id = category.id
        apply_prediction(transaction, prediction)
        updated_count += 1
    db.commit()
    db.refresh(tag)
    return PersonTagResult(tag=_tag_response(tag), updated_count=updated_count)


@router.delete(
    "/api/people/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=protected_mutation,
)
def delete_person_tag(
    tag_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    tag = db.scalar(
        select(CounterpartyTag).where(
            CounterpartyTag.id == tag_id, CounterpartyTag.user_id == current_user.id
        )
    )
    if tag is None:
        raise _not_found("Person tag")
    db.delete(tag)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
