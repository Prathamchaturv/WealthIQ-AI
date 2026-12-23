"""Recognise transfers to individuals and apply person-specific rules."""

from dataclasses import dataclass
from decimal import Decimal

from app.services.categorization.categories import FRIENDS_AND_FAMILY
from app.services.categorization.cleaner import MERCHANT_CHANNELS, CleanedNarration
from app.services.categorization.knowledge import Knowledge
from app.services.categorization.text import contains_phrase

RELATIONSHIPS = ("friend", "family", "landlord", "maid", "tutor", "other")
RELATIONSHIP_CATEGORIES: dict[str, str] = {
    "friend": FRIENDS_AND_FAMILY,
    "family": FRIENDS_AND_FAMILY,
    "landlord": "Housing",
    "maid": "Housing",
    "tutor": "Education",
    "other": FRIENDS_AND_FAMILY,
}
RELATIONSHIP_LABELS: dict[str, str] = {
    "friend": "friend",
    "family": "family member",
    "landlord": "landlord",
    "maid": "household help",
    "tutor": "tutor",
    "other": "person",
}

# Remarks on a transfer to a person that override Friends & Family.
_REMARK_RULES: tuple[tuple[tuple[tuple[str, ...], ...], str, str], ...] = (
    (
        (("rent",), ("house", "rent"), ("room", "rent"), ("flat", "rent"), ("pg",), ("pg", "rent")),
        "Housing",
        "rent",
    ),
    (
        (("maid",), ("cook",), ("house", "help"), ("servant",), ("watchman",), ("bai",), ("maid", "salary")),
        "Housing",
        "household help",
    ),
    (
        (("tuition",), ("tution",), ("tuition", "fees"), ("coaching", "fees"), ("school", "fees")),
        "Education",
        "tuition",
    ),
)

STRONG_PERSON_CONFIDENCE = Decimal("0.8500")
SINGLE_NAME_CONFIDENCE = Decimal("0.7000")


@dataclass(frozen=True)
class PersonSignal:
    strong: bool
    confidence: Decimal
    name_tokens: tuple[str, ...]


def remark_rule(remark: str) -> tuple[str, str] | None:
    """Return (category, matched rule) when a person-transfer remark names a known purpose."""
    words = remark.split()
    for phrases, category, label in _REMARK_RULES:
        if any(contains_phrase(words, phrase) for phrase in phrases):
            return category, label
    return None


def _split_compact_name(word: str, knowledge: Knowledge) -> tuple[str, str] | None:
    for cut in range(3, len(word) - 1):
        first, rest = word[:cut], word[cut:]
        if first in knowledge.first_names and (rest in knowledge.surnames or rest in knowledge.first_names):
            return first, rest
    return None


def person_signal(cleaned: CleanedNarration, knowledge: Knowledge) -> PersonSignal | None:
    """Decide whether the payee looks like an individual.

    Strong: the name has no business words and contains a known first name or surname.
    Weak: a short, purely alphabetic name with no business words sent over UPI/IMPS/NEFT;
    it may be a person whose name is not in the list, so it is never sent to an LLM.
    """
    if cleaned.channel in MERCHANT_CHANNELS or cleaned.channel == "atm":
        return None
    words = cleaned.payee.split()
    if not 1 <= len(words) <= 4:
        return None
    if any(not word.isalpha() or len(word) < 2 for word in words):
        return None
    if any(word in knowledge.business_words or word in knowledge.shop_words for word in words):
        return None
    if len(words) == 1 and words[0] not in knowledge.first_names:
        split = _split_compact_name(words[0], knowledge)
        if split:
            words = list(split)
    hits = sum(word in knowledge.first_names or word in knowledge.surnames for word in words)
    if hits and len(words) >= 2:
        return PersonSignal(True, STRONG_PERSON_CONFIDENCE, tuple(words))
    if hits and words[0] in knowledge.first_names:
        return PersonSignal(True, SINGLE_NAME_CONFIDENCE, tuple(words))
    if 2 <= len(words) <= 3 and (cleaned.is_transfer_channel or cleaned.channel is None):
        return PersonSignal(False, Decimal("0.0000"), tuple(words))
    return None
