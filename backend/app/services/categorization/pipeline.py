"""The layered categorizer.

Order: your corrections -> your person tags -> merchant dictionary -> income keywords ->
bank charges -> local-shop words -> person rule -> text model -> (optional LLM) -> review.
Every prediction records which layer decided it and why.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import CounterpartyTag, MerchantLLMCache, Transaction, UserCategory
from app.services.categorization.categories import (
    CATEGORY_TYPES,
    FRIENDS_AND_FAMILY,
    category_type_allowed,
)
from app.services.categorization.cleaner import CleanedNarration, clean_transaction
from app.services.categorization.knowledge import Knowledge, default_knowledge
from app.services.categorization.llm_fallback import LLMCategoryLookup
from app.services.categorization.model import CategoryModel, model_for_corrections
from app.services.categorization.people import (
    RELATIONSHIP_CATEGORIES,
    RELATIONSHIP_LABELS,
    person_signal,
    remark_rule,
)

CORRECTION_CONFIDENCE = Decimal("0.9700")
TAG_CONFIDENCE = Decimal("0.9700")
DICTIONARY_CONFIDENCE = Decimal("0.9700")
KEYWORD_CONFIDENCE = Decimal("0.9000")
LOCAL_SHOP_CONFIDENCE = Decimal("0.8000")
LLM_CONFIDENCE = Decimal("0.7500")
_FOUR_PLACES = Decimal("0.0001")
_MAX_CORRECTION_ROWS = 300
_REASON_LENGTH = 200


@dataclass(frozen=True)
class CategoryPrediction:
    name: str
    category_type: str
    confidence: Decimal
    source: str
    reason: str = ""
    needs_review: bool = False
    counterparty_key: str | None = None
    counterparty_name: str | None = None
    is_person: bool = False


@dataclass(frozen=True)
class PersonTagInfo:
    relationship: str
    display_name: str
    category_name: str | None


def _lookup(mapping: Mapping[str, object], key: str | None) -> object | None:
    """Exact key match, else a prefix match for truncated names (at least 6 characters)."""
    if not key:
        return None
    if key in mapping:
        return mapping[key]
    if len(key) < 6:
        return None
    for known, value in mapping.items():
        if len(known) >= 6 and (known.startswith(key) or key.startswith(known)):
            return value
    return None


def _quoted(value: str) -> str:
    return f"'{value.title()}'" if value else "this payee"


def _prediction(
    category: str,
    confidence: Decimal,
    source: str,
    reason: str,
    cleaned: CleanedNarration,
    *,
    needs_review: bool = False,
    is_person: bool = False,
) -> CategoryPrediction:
    return CategoryPrediction(
        name=category,
        category_type=CATEGORY_TYPES.get(category, "both"),
        confidence=confidence.quantize(_FOUR_PLACES),
        source=source,
        reason=reason[:_REASON_LENGTH],
        needs_review=needs_review,
        counterparty_key=cleaned.counterparty_key,
        counterparty_name=cleaned.display_name or None,
        is_person=is_person,
    )


def categorize_cleaned(
    cleaned: CleanedNarration,
    direction: str,
    *,
    knowledge: Knowledge,
    model: Callable[[], CategoryModel] | CategoryModel | None,
    threshold: Decimal,
    corrections: Mapping[str, Mapping[str, str]] | None = None,
    tags: Mapping[str, PersonTagInfo] | None = None,
    llm: Callable[[str, str], str | None] | None = None,
) -> CategoryPrediction:
    if direction not in ("income", "expense"):
        raise ValueError(f"Unsupported transaction direction: {direction}")
    key = cleaned.counterparty_key
    payee = cleaned.payee

    corrected = _lookup(corrections or {}, key)
    if isinstance(corrected, Mapping) and direction in corrected:
        category = str(corrected[direction])
        return _prediction(
            category,
            CORRECTION_CONFIDENCE,
            "correction",
            f"You categorized {_quoted(payee)} as {category} before.",
            cleaned,
        )

    tag = _lookup(tags or {}, key)
    if isinstance(tag, PersonTagInfo):
        label = RELATIONSHIP_LABELS[tag.relationship]
        category = tag.category_name or RELATIONSHIP_CATEGORIES[tag.relationship]
        reason = f"You tagged {tag.display_name} as your {label}."
        rule = remark_rule(cleaned.remark)
        if rule and tag.category_name is None and tag.relationship in ("friend", "family", "other"):
            category = rule[0]
            reason += f" The remark mentions {rule[1]}."
        if not category_type_allowed(category, direction):
            category = FRIENDS_AND_FAMILY
        return _prediction(category, TAG_CONFIDENCE, "person_tag", reason, cleaned, is_person=True)

    own_transfer = knowledge.match_own_transfer(cleaned)
    if own_transfer:
        return _prediction(
            "Transfers",
            KEYWORD_CONFIDENCE,
            "keyword",
            f"Looks like a transfer between your own accounts ('{own_transfer.matched}').",
            cleaned,
        )

    merchant = knowledge.match_merchant(cleaned, direction)
    if merchant:
        return _prediction(
            merchant.category,
            DICTIONARY_CONFIDENCE,
            "dictionary",
            f"Matched {merchant.label} in the merchant list (from '{merchant.matched}').",
            cleaned,
        )

    income = knowledge.match_income_keyword(cleaned, direction)
    if income:
        return _prediction(
            income.category,
            KEYWORD_CONFIDENCE,
            "keyword",
            f"Incoming payment mentions '{income.matched}'.",
            cleaned,
        )

    other = knowledge.match_other(cleaned)
    if other:
        return _prediction(
            "Other", KEYWORD_CONFIDENCE, "keyword", f"Bank charge or cash: {other.label}.", cleaned
        )

    shop = knowledge.match_local_shop(cleaned, direction)
    if shop:
        return _prediction(
            shop.category,
            LOCAL_SHOP_CONFIDENCE,
            "local_shop",
            f"Shop name contains '{shop.matched}', a common {shop.category.lower()} word.",
            cleaned,
        )

    person = person_signal(cleaned, knowledge)
    if person and person.strong:
        category, reason = FRIENDS_AND_FAMILY, f"{_quoted(payee)} looks like a person's name."
        rule = remark_rule(cleaned.remark)
        if rule and category_type_allowed(rule[0], direction):
            category = rule[0]
            reason += f" The remark mentions {rule[1]}."
        return _prediction(category, person.confidence, "person_rule", reason, cleaned, is_person=True)

    resolved_model = model() if callable(model) and not isinstance(model, CategoryModel) else model
    guess = resolved_model.predict(cleaned.model_text, direction) if resolved_model else None
    possible_person = person is not None
    if guess is not None:
        category = guess.category
        confidence = Decimal(str(guess.confidence))
        reason = f"Text model is {round(guess.confidence * 100)}% sure it is {category}"
        if guess.alternatives:
            alternative, probability = guess.alternatives[0]
            reason += f" (next: {alternative} {round(probability * 100)}%)"
        reason += "."
        if category == FRIENDS_AND_FAMILY:
            rule = remark_rule(cleaned.remark)
            if rule and category_type_allowed(rule[0], direction):
                category = rule[0]
                reason += f" The remark mentions {rule[1]}."
        if confidence >= threshold:
            return _prediction(
                category, confidence, "model", reason, cleaned,
                is_person=possible_person or category == FRIENDS_AND_FAMILY,
            )
    else:
        category, confidence = "Other", Decimal("0")
        reason = "No usable text in this transaction."

    if llm is not None and payee and not possible_person:
        answer = llm(payee, direction)
        if answer:
            return _prediction(
                answer,
                LLM_CONFIDENCE,
                "llm",
                f"Looked up {_quoted(payee)} with an AI model (only the name was sent).",
                cleaned,
            )

    return _prediction(
        category,
        confidence,
        "model" if guess is not None else "fallback",
        f"Needs review: {reason}",
        cleaned,
        needs_review=True,
        is_person=possible_person,
    )


class Categorizer:
    """Categorizes transactions for one user. Build one per request or import batch."""

    def __init__(
        self,
        db: Session,
        *,
        user_id: UUID,
        knowledge: Knowledge | None = None,
        use_llm: bool = True,
        llm_client: object | None = None,
    ):
        self.db = db
        self.user_id = user_id
        self.knowledge = knowledge or default_knowledge()
        settings = get_settings()
        self.threshold = settings.categorization_review_threshold
        self._corrections, self._correction_rows = self._load_corrections()
        self._tags = self._load_tags()
        self._model: CategoryModel | None = None
        self._llm: LLMCategoryLookup | None = None
        if use_llm and settings.llm_categorization_enabled:
            self._llm = LLMCategoryLookup(
                model=settings.llm_categorization_model,
                api_key=(
                    settings.anthropic_api_key.get_secret_value()
                    if settings.anthropic_api_key
                    else None
                ),
                max_calls=settings.llm_categorization_max_calls_per_batch,
                client=llm_client,
            )

    def clean(self, merchant: str | None, description: str | None) -> CleanedNarration:
        return clean_transaction(
            merchant, description, protected_tokens=self.knowledge.protected_tokens
        )

    def _load_corrections(self) -> tuple[dict[str, dict[str, str]], list[tuple[str, str]]]:
        rows = self.db.execute(
            select(
                Transaction.merchant,
                Transaction.description,
                Transaction.direction,
                UserCategory.name,
            )
            .join(UserCategory, UserCategory.id == Transaction.category_id)
            .where(
                Transaction.user_id == self.user_id,
                UserCategory.user_id == self.user_id,
                Transaction.categorization_source == "manual",
            )
            .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
            .limit(_MAX_CORRECTION_ROWS)
        )
        corrections: dict[str, dict[str, str]] = {}
        model_rows: list[tuple[str, str]] = []
        for merchant, description, direction, category in rows:
            cleaned = self.clean(merchant, description)
            key = cleaned.counterparty_key
            if key:
                corrections.setdefault(key, {}).setdefault(direction, category)
            if cleaned.model_text:
                model_rows.append((cleaned.model_text, category))
        return corrections, sorted(model_rows)

    def _load_tags(self) -> dict[str, PersonTagInfo]:
        rows = self.db.execute(
            select(CounterpartyTag, UserCategory.name)
            .outerjoin(UserCategory, UserCategory.id == CounterpartyTag.category_id)
            .where(CounterpartyTag.user_id == self.user_id)
        )
        return {
            tag.counterparty_key: PersonTagInfo(tag.relation, tag.display_name, category_name)
            for tag, category_name in rows
        }

    def _get_model(self) -> CategoryModel:
        if self._model is None:
            self._model = model_for_corrections(self._correction_rows, scope=str(self.user_id))
        return self._model

    def _llm_lookup(self, payee: str, direction: str) -> str | None:
        if self._llm is None:
            return None
        key = payee[:120]
        cached = self.db.scalar(
            select(MerchantLLMCache).where(
                MerchantLLMCache.user_id == self.user_id,
                MerchantLLMCache.merchant_key == key,
            )
        )
        if cached is not None:
            answer = cached.category_name
        else:
            categories = [name for name in CATEGORY_TYPES if category_type_allowed(name, direction)]
            answer = self._llm.lookup(payee, direction, categories)
            self.db.add(
                MerchantLLMCache(
                    user_id=self.user_id,
                    merchant_key=key,
                    category_name=answer,
                    model=self._llm.model[:60],
                )
            )
            self.db.flush()
        if answer and category_type_allowed(answer, direction):
            return answer
        return None

    def predict(
        self, merchant: str | None, description: str | None, direction: str
    ) -> CategoryPrediction:
        return categorize_cleaned(
            self.clean(merchant, description),
            direction,
            knowledge=self.knowledge,
            model=self._get_model,
            threshold=self.threshold,
            corrections=self._corrections,
            tags=self._tags,
            llm=self._llm_lookup if self._llm is not None else None,
        )


    def suggestions(
        self, merchant: str | None, description: str | None, direction: str, limit: int = 3
    ) -> list[tuple[str, float]]:
        """The text model's top categories, for one-click choices in the review queue."""
        guess = self._get_model().predict(self.clean(merchant, description).model_text, direction)
        if guess is None:
            return []
        return [(guess.category, guess.confidence), *guess.alternatives][:limit]


def predict_category(
    db: Session,
    *,
    user_id: UUID,
    merchant: str | None,
    description: str,
    direction: str,
) -> CategoryPrediction:
    return Categorizer(db, user_id=user_id).predict(merchant, description, direction)


def apply_prediction(transaction: Transaction, prediction: CategoryPrediction) -> None:
    transaction.categorization_source = prediction.source
    transaction.categorization_confidence = prediction.confidence
    transaction.categorization_reason = prediction.reason[:_REASON_LENGTH] or None
    transaction.needs_review = prediction.needs_review
    transaction.counterparty_key = prediction.counterparty_key


def counterparty_key_for(merchant: str | None, description: str | None) -> str | None:
    knowledge = default_knowledge()
    return clean_transaction(
        merchant, description, protected_tokens=knowledge.protected_tokens
    ).counterparty_key


def manual_prediction(
    category: UserCategory, *, merchant: str | None, description: str | None
) -> CategoryPrediction:
    """The prediction recorded when the user picks the category themselves."""
    return CategoryPrediction(
        name=category.name,
        category_type=category.category_type,
        confidence=Decimal("1.0000"),
        source="manual",
        reason="You chose this category.",
        needs_review=False,
        counterparty_key=counterparty_key_for(merchant, description),
    )
