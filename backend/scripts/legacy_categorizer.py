"""The categorizer WealthIQ used before Phase 1, kept only as a benchmark baseline.

Keyword substring rules, then a word-level TF-IDF + logistic regression model trained on
32 hand-written sentences, then 'Other' below 0.30 confidence. User corrections are left
out here: the benchmark compares both methods without any user history.
"""

import re
import unicodedata
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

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



def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[^\w&]+", " ", value).split())


def _allowed(name: str, direction: str) -> bool:
    return CATEGORY_TYPES.get(name, "both") in (direction, "both")


@lru_cache(maxsize=2)
def _classifier(direction: str):
    texts = [text for text, label in _TRAINING_EXAMPLES if _allowed(label, direction)]
    labels = [label for _, label in _TRAINING_EXAMPLES if _allowed(label, direction)]
    classifier = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True),
        LogisticRegression(max_iter=500, random_state=0),
    )
    classifier.fit(texts, labels)
    return classifier


def legacy_predict(merchant: str | None, description: str, direction: str) -> tuple[str, float, str]:
    """Return (category, confidence, source) exactly as the old pipeline would, minus corrections."""
    text = _normalize(f"{merchant or ''} {description}")
    if text:
        for category, keywords in _RULES:
            if _allowed(category, direction) and any(_normalize(k) in text for k in keywords):
                return category, 0.99, "rule"
        classifier = _classifier(direction)
        probabilities = classifier.predict_proba([text])[0]
        best = int(probabilities.argmax())
        label = str(classifier.classes_[best])
        confidence = float(probabilities[best])
        if confidence >= 0.30 and _allowed(label, direction):
            return label, confidence, "model"
    return "Other", 0.0, "fallback"
