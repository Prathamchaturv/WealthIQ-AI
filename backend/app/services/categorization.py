import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from app.models import Transaction, UserCategory

CATEGORY_TYPES: dict[str, str] = {
    "Food & Dining": "expense",
    "Groceries": "expense",
    "Shopping": "expense",
    "Transportation": "expense",
    "Housing": "expense",
    "Utilities": "expense",
    "Healthcare": "expense",
    "Education": "expense",
    "Entertainment": "expense",
    "Travel": "expense",
    "Subscriptions": "expense",
    "Salary": "income",
    "Freelance Income": "income",
    "Investments": "both",
    "Transfers": "both",
    "Other": "both",
}

CATEGORY_COLORS: dict[str, str] = {
    "Food & Dining": "#dd796d",
    "Groceries": "#6e9d82",
    "Shopping": "#e5a56a",
    "Transportation": "#7088a3",
    "Housing": "#546579",
    "Utilities": "#d99b59",
    "Healthcare": "#b4778e",
    "Education": "#638d78",
    "Entertainment": "#8f7cab",
    "Travel": "#5c9eac",
    "Subscriptions": "#c67d67",
    "Salary": "#16845b",
    "Freelance Income": "#589477",
    "Investments": "#597e9b",
    "Transfers": "#8b938d",
    "Other": "#9ba39d",
}

_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Salary", ("salary", "payroll", "wages", "monthly pay")),
    ("Freelance Income", ("freelance", "upwork", "fiverr", "client payment")),
    ("Investments", ("dividend", "mutual fund", "interest credit", "stock sale", "investment")),
    ("Transfers", ("own account", "account transfer", "upi transfer", "internal transfer")),
    ("Housing", ("rent", "landlord", "mortgage", "apartment lease")),
    ("Utilities", ("electricity", "utility bill", "water bill", "broadband", "internet bill", "mobile bill")),
    ("Healthcare", ("pharmacy", "hospital", "clinic", "doctor", "medical")),
    ("Education", ("tuition", "school fee", "college fee", "course fee", "udemy")),
    ("Travel", ("airline", "flight", "hotel", "airbnb", "travel booking")),
    ("Subscriptions", ("netflix", "spotify", "prime video", "icloud", "subscription")),
    ("Transportation", ("uber", "ola", "rapido", "metro", "petrol", "fuel", "parking", "bus fare")),
    ("Groceries", ("bigbasket", "blinkit", "zepto", "instamart", "grocery", "supermarket")),
    ("Entertainment", ("cinema", "movie ticket", "theatre", "steam games", "concert")),
    ("Food & Dining", ("swiggy", "zomato", "restaurant", "cafe", "coffee shop", "pizza")),
    ("Shopping", ("amazon", "flipkart", "myntra", "ajio", "retail purchase")),
)

_TRAINING_EXAMPLES: tuple[tuple[str, str], ...] = (
    ("restaurant dinner cafe coffee shop pizza delivery", "Food & Dining"),
    ("swiggy zomato food order dine out", "Food & Dining"),
    ("grocery supermarket fresh produce bigbasket", "Groceries"),
    ("blinkit zepto milk vegetables pantry", "Groceries"),
    ("amazon flipkart online shopping clothing shoes", "Shopping"),
    ("myntra ajio retail purchase household items", "Shopping"),
    ("uber ola taxi metro bus fare petrol fuel", "Transportation"),
    ("rapido ride train pass parking toll", "Transportation"),
    ("monthly rent landlord apartment lease", "Housing"),
    ("home loan mortgage property rent", "Housing"),
    ("electricity water internet broadband mobile bill", "Utilities"),
    ("gas utility power fiber connection bill", "Utilities"),
    ("doctor clinic hospital pharmacy medicine", "Healthcare"),
    ("health insurance lab test medical care", "Healthcare"),
    ("school tuition college course books", "Education"),
    ("university fee online learning certification", "Education"),
    ("cinema movie ticket concert streaming game", "Entertainment"),
    ("theatre amusement park music event", "Entertainment"),
    ("airline flight hotel vacation booking", "Travel"),
    ("airbnb resort travel ticket holiday", "Travel"),
    ("netflix spotify cloud storage monthly plan", "Subscriptions"),
    ("prime video icloud youtube premium membership", "Subscriptions"),
    ("salary payroll monthly wages employer credit", "Salary"),
    ("paycheck salary deposit monthly pay", "Salary"),
    ("freelance client invoice upwork project payment", "Freelance Income"),
    ("consulting gig fiverr contract income", "Freelance Income"),
    ("dividend mutual fund interest credit stock investment", "Investments"),
    ("brokerage return bond interest investment", "Investments"),
    ("transfer between own accounts internal movement", "Transfers"),
    ("upi transfer to savings account", "Transfers"),
    ("miscellaneous purchase other expense", "Other"),
    ("unclassified transaction payment", "Other"),
)


@dataclass(frozen=True)
class CategoryPrediction:
    name: str
    category_type: str
    confidence: Decimal
    source: str


def ensure_default_categories(db: Session, *, user_id: UUID) -> list[UserCategory]:
    existing = {
        category.name.casefold(): category
        for category in db.scalars(
            select(UserCategory).where(UserCategory.user_id == user_id)
        )
    }
    created = False
    for name, category_type in CATEGORY_TYPES.items():
        if name.casefold() in existing:
            continue
        category = UserCategory(
            user_id=user_id,
            name=name,
            category_type=category_type,
            color=CATEGORY_COLORS[name],
        )
        db.add(category)
        existing[name.casefold()] = category
        created = True
    if created:
        db.commit()
        for category in existing.values():
            db.refresh(category)
    return list(existing.values())


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[^\w&]+", " ", value).split())


def _category_type_allowed(name: str, direction: str) -> bool:
    return CATEGORY_TYPES.get(name, "both") in (direction, "both")


def _learned_examples(
    db: Session, *, user_id: UUID, direction: str
) -> tuple[list[str], list[str]]:
    rows = db.execute(
        select(Transaction.merchant, Transaction.description, UserCategory.name)
        .join(UserCategory, UserCategory.id == Transaction.category_id)
        .where(
            Transaction.user_id == user_id,
            Transaction.categorization_source == "manual",
            Transaction.category_id.is_not(None),
            Transaction.direction == direction,
        )
        .order_by(Transaction.occurred_at.desc())
        .limit(500)
    )
    texts: list[str] = []
    labels: list[str] = []
    for merchant, description, label in rows:
        if label and _category_type_allowed(label, direction):
            texts.append(f"{merchant or ''} {description}")
            labels.append(label)
    return texts, labels


def _manual_merchant_correction(
    db: Session,
    *,
    user_id: UUID,
    merchant: str | None,
    direction: str,
) -> tuple[str, str] | None:
    if not merchant:
        return None
    expected = _normalize(merchant)
    rows = db.execute(
        select(Transaction.merchant, UserCategory.name, UserCategory.category_type)
        .join(Transaction, Transaction.category_id == UserCategory.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.categorization_source == "manual",
            Transaction.direction == direction,
            Transaction.merchant.is_not(None),
        )
        .order_by(Transaction.occurred_at.desc())
        .limit(500)
    )
    for corrected_merchant, name, category_type in rows:
        if corrected_merchant and _normalize(corrected_merchant) == expected:
            return name, category_type
    return None


def predict_category(
    db: Session,
    *,
    user_id: UUID,
    merchant: str | None,
    description: str,
    direction: str,
) -> CategoryPrediction:
    text = _normalize(f"{merchant or ''} {description}")
    if direction not in ("income", "expense"):
        raise ValueError(f"Unsupported transaction direction: {direction}")
    correction = _manual_merchant_correction(
        db, user_id=user_id, merchant=merchant, direction=direction
    )
    if correction:
        name, category_type = correction
        return CategoryPrediction(name, category_type, Decimal("0.9500"), "model")
    if text:
        for category, keywords in _RULES:
            if not _category_type_allowed(category, direction):
                continue
            if any(_normalize(keyword) in text for keyword in keywords):
                return CategoryPrediction(
                    category,
                    CATEGORY_TYPES[category],
                    Decimal("0.9900"),
                    "rule",
                )

    training_texts = [
        sample for sample, category in _TRAINING_EXAMPLES
        if _category_type_allowed(category, direction)
    ]
    training_labels = [
        category for _, category in _TRAINING_EXAMPLES
        if _category_type_allowed(category, direction)
    ]
    learned_texts, learned_labels = _learned_examples(
        db, user_id=user_id, direction=direction
    )
    training_texts.extend(learned_texts)
    training_labels.extend(learned_labels)

    if text:
        classifier = make_pipeline(
            TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True),
            LogisticRegression(max_iter=500, random_state=0),
        )
        classifier.fit(training_texts, training_labels)
        probabilities = classifier.predict_proba([text])[0]
        best_index = int(probabilities.argmax())
        confidence = Decimal(str(float(probabilities[best_index]))).quantize(
            Decimal("0.0001")
        )
        label = str(classifier.classes_[best_index])
        if confidence >= Decimal("0.30") and _category_type_allowed(label, direction):
            category_type = CATEGORY_TYPES.get(label, direction)
            return CategoryPrediction(label, category_type, confidence, "model")

    return CategoryPrediction("Other", "both", Decimal("0.0000"), "fallback")


def get_or_create_category(
    db: Session,
    *,
    user_id: UUID,
    name: str,
    direction: str,
) -> UserCategory:
    category = db.scalar(
        select(UserCategory).where(
            UserCategory.user_id == user_id,
            UserCategory.name.ilike(name),
        )
    )
    if category is not None:
        if category.category_type not in (direction, "both"):
            raise ValueError(f"Category '{name}' is not valid for {direction} transactions.")
        return category
    category_type = CATEGORY_TYPES.get(name, direction)
    category = UserCategory(
        user_id=user_id,
        name=name,
        category_type=category_type,
        color=CATEGORY_COLORS.get(name),
    )
    db.add(category)
    db.flush()
    return category


def category_prediction(
    db: Session, *, user_id: UUID, transaction: Transaction
) -> CategoryPrediction:
    if transaction.category is None:
        return CategoryPrediction("Other", "both", Decimal("0.0000"), "fallback")
    return CategoryPrediction(
        transaction.category.name,
        transaction.category.category_type,
        transaction.categorization_confidence or Decimal("1.0000"),
        transaction.categorization_source,
    )
