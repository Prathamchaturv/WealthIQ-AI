"""Merchant dictionary, local-shop words and keyword rules loaded from app/data."""

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.services.categorization.categories import category_type_allowed
from app.services.categorization.cleaner import CleanedNarration
from app.services.categorization.text import compact, contains_phrase, normalize_text

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Merchant:
    name: str
    category: str
    group: str
    direction: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class KnowledgeMatch:
    category: str
    label: str
    matched: str


@dataclass(frozen=True)
class _Alias:
    tokens: tuple[str, ...]
    compact: str
    merchant: Merchant


def _direction_allowed(merchant: Merchant, direction: str) -> bool:
    return merchant.direction in (direction, "both") and category_type_allowed(
        merchant.category, direction
    )


def _phrases(values: Iterable[str]) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(normalize_text(value).split()) for value in values if normalize_text(value))


@dataclass
class Knowledge:
    merchants: tuple[Merchant, ...]
    expense_terms: dict[str, tuple[str, ...]]
    income_keywords: dict[str, tuple[str, ...]]
    other_keywords: tuple[str, ...]
    business_words: frozenset[str]
    first_names: frozenset[str]
    surnames: frozenset[str]
    shop_prefixes: tuple[str, ...]
    shop_suffixes: tuple[str, ...]
    transfer_keywords: tuple[str, ...] = ()
    _by_first_token: dict[str, list[_Alias]] = field(init=False, repr=False)
    _compact_aliases: list[_Alias] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._by_first_token = defaultdict(list)
        self._compact_aliases = []
        for merchant in self.merchants:
            for alias in merchant.aliases:
                alias_tokens = tuple(normalize_text(alias).split())
                if not alias_tokens:
                    continue
                entry = _Alias(alias_tokens, "".join(alias_tokens), merchant)
                self._by_first_token[alias_tokens[0]].append(entry)
                if len(entry.compact) >= 5:
                    self._compact_aliases.append(entry)
        self._term_phrases = {
            category: _phrases(terms) for category, terms in self.expense_terms.items()
        }
        self._income_phrases = {
            category: _phrases(terms) for category, terms in self.income_keywords.items()
        }
        self._other_phrases = _phrases(self.other_keywords)
        self._transfer_phrases = _phrases(self.transfer_keywords)
        self.shop_words = frozenset(
            token
            for phrases in self._term_phrases.values()
            for phrase in phrases
            for token in phrase
        )
        self.protected_tokens = frozenset(
            token
            for merchant in self.merchants
            for alias in merchant.aliases
            for token in normalize_text(alias).split()
            if any(character.isdigit() for character in token)
        )

    # ------------------------------------------------------------------ loading
    @classmethod
    def from_files(cls, data_dir: Path = DATA_DIR) -> "Knowledge":
        merchants_data = json.loads((data_dir / "merchants_in.json").read_text(encoding="utf-8"))
        shop_data = json.loads((data_dir / "local_shop_terms.json").read_text(encoding="utf-8"))
        people_data = json.loads((data_dir / "people_names.json").read_text(encoding="utf-8"))
        merchants: list[Merchant] = []
        for group in merchants_data["groups"]:
            for entry in group["merchants"]:
                values = [entry] if isinstance(entry, str) else list(entry)
                name = values[0]
                # A plain string is its own alias; in a list only the listed aliases match,
                # so display names such as "Park+" or "Vi" never match generic words.
                aliases = tuple(dict.fromkeys(values if len(values) == 1 else values[1:]))
                merchants.append(
                    Merchant(
                        name=name,
                        category=group["category"],
                        group=group["group"],
                        direction=group.get("direction", "expense"),
                        aliases=aliases,
                    )
                )
        return cls(
            merchants=tuple(merchants),
            expense_terms={key: tuple(value) for key, value in shop_data["expense_terms"].items()},
            income_keywords={
                key: tuple(value) for key, value in shop_data["income_keywords"].items()
            },
            other_keywords=tuple(shop_data["other_keywords"]),
            business_words=frozenset(normalize_text(word) for word in shop_data["business_words"]),
            first_names=frozenset(people_data["first_names"]),
            surnames=frozenset(people_data["surnames"]),
            shop_prefixes=tuple(shop_data["shop_name_prefixes"]),
            shop_suffixes=tuple(shop_data["shop_name_suffixes"]),
            transfer_keywords=tuple(shop_data.get("transfer_keywords", ())),
        )

    def restricted(
        self,
        *,
        merchants: Iterable[Merchant] | None = None,
        first_names: Iterable[str] | None = None,
        surnames: Iterable[str] | None = None,
        shop_prefixes: Iterable[str] | None = None,
    ) -> "Knowledge":
        """A copy limited to the given entities; used by the benchmark to hold entities out."""
        return Knowledge(
            merchants=tuple(merchants) if merchants is not None else self.merchants,
            expense_terms=self.expense_terms,
            income_keywords=self.income_keywords,
            other_keywords=self.other_keywords,
            business_words=self.business_words,
            first_names=frozenset(first_names) if first_names is not None else self.first_names,
            surnames=frozenset(surnames) if surnames is not None else self.surnames,
            shop_prefixes=tuple(shop_prefixes) if shop_prefixes is not None else self.shop_prefixes,
            shop_suffixes=self.shop_suffixes,
            transfer_keywords=self.transfer_keywords,
        )

    # ----------------------------------------------------------------- matching
    def match_merchant(
        self, cleaned: CleanedNarration, direction: str
    ) -> KnowledgeMatch | None:
        best: tuple[int, _Alias, str] | None = None
        for text in dict.fromkeys(part for part in (cleaned.name, cleaned.slug) if part):
            for score, alias, matched in self._merchant_candidates(text):
                if not _direction_allowed(alias.merchant, direction):
                    continue
                if best is None or score > best[0]:
                    best = (score, alias, matched)
        if best is None:
            return None
        _, alias, matched = best
        return KnowledgeMatch(alias.merchant.category, alias.merchant.name, matched)

    def _merchant_candidates(self, text: str) -> Iterable[tuple[int, _Alias, str]]:
        """Yield (score, alias, matched text). Score is twice the matched length, minus one
        for a truncated match, so an exact match beats a truncated one of the same length."""
        words = text.split()
        last = len(words) - 1
        for index, word in enumerate(words):
            for alias in self._by_first_token.get(word, ()):
                size = len(alias.tokens)
                window = tuple(words[index : index + size])
                if window == alias.tokens:
                    yield 2 * len(alias.compact), alias, " ".join(window)
                elif (
                    index + size - 1 == last
                    and size > 1
                    and window[:-1] == alias.tokens[:-1]
                    and len(words[last]) >= 4
                    and alias.tokens[-1].startswith(words[last])
                ):
                    yield 2 * len("".join(window)) - 1, alias, " ".join(window)
        text_compact = text.replace(" ", "")
        boundaries = [0]
        for word in words[:-1]:
            boundaries.append(boundaries[-1] + len(word))
        for alias in self._compact_aliases:
            position = text_compact.find(alias.compact)
            if position >= 0 and (len(alias.compact) >= 6 or position in boundaries):
                yield 2 * len(alias.compact), alias, alias.compact
                continue
            for start in boundaries:
                tail = text_compact[start:]
                if (
                    len(tail) >= 6
                    and len(tail) >= 0.7 * len(alias.compact)
                    and tail != alias.compact
                    and alias.compact.startswith(tail)
                ):
                    yield 2 * len(tail) - 1, alias, tail
                    break

    def match_local_shop(
        self, cleaned: CleanedNarration, direction: str
    ) -> KnowledgeMatch | None:
        words = f"{cleaned.name} {cleaned.slug}".split()
        name_words = cleaned.name.split()
        slug_compact = cleaned.slug.replace(" ", "")
        best: tuple[int, str, str] | None = None
        for category, phrases in self._term_phrases.items():
            if not category_type_allowed(category, direction):
                continue
            for phrase in phrases:
                joined = " ".join(phrase)
                phrase_compact = "".join(phrase)
                hit = (
                    contains_phrase(words, phrase)
                    or (len(phrase_compact) >= 5 and phrase_compact in slug_compact)
                    or _truncated_tail_match(name_words, phrase)
                )
                if hit and (best is None or len(joined) > best[0]):
                    best = (len(joined), category, joined)
        if best is None:
            return None
        return KnowledgeMatch(best[1], best[2], best[2])

    def match_income_keyword(
        self, cleaned: CleanedNarration, direction: str
    ) -> KnowledgeMatch | None:
        """Keywords in the remark win over keywords in the payer's name, so
        'SUNRISE CONSULTING PVT LTD / SALARY NOV' is salary, not freelance income."""
        if direction != "income":
            return None
        for text in (cleaned.remark, f"{cleaned.name} {cleaned.slug}"):
            words = text.split()
            best: tuple[int, str, str] | None = None
            for category, phrases in self._income_phrases.items():
                for phrase in phrases:
                    joined = " ".join(phrase)
                    if contains_phrase(words, phrase) and (best is None or len(joined) > best[0]):
                        best = (len(joined), category, joined)
            if best is not None:
                return KnowledgeMatch(best[1], best[2], best[2])
        return None

    def match_own_transfer(self, cleaned: CleanedNarration) -> KnowledgeMatch | None:
        """Money moved between the user's own accounts, e.g. 'IMPS/SELF TRANSFER/own a/c'."""
        words = normalize_text(cleaned.raw).split()
        for phrase in self._transfer_phrases:
            if contains_phrase(words, phrase):
                joined = " ".join(phrase)
                return KnowledgeMatch("Transfers", joined, joined)
        return None

    def match_other(self, cleaned: CleanedNarration) -> KnowledgeMatch | None:
        if cleaned.channel == "atm":
            return KnowledgeMatch("Other", "ATM cash withdrawal", "atm")
        # Bank charges are worded by the bank itself, so match the whole narration:
        # the cleaner drops tokens such as 'chq' that these phrases need.
        words = normalize_text(cleaned.raw).split()
        for phrase in self._other_phrases:
            if contains_phrase(words, phrase):
                joined = " ".join(phrase)
                return KnowledgeMatch("Other", joined, joined)
        return None


def _truncated_tail_match(words: list[str], phrase: tuple[str, ...]) -> bool:
    """True when the name ends with the phrase cut short, e.g. 'sagar vegetabl'."""
    if not words or len(words[-1]) < 4 or len(phrase) > len(words):
        return False
    window = words[len(words) - len(phrase):]
    return (
        tuple(window[:-1]) == phrase[:-1]
        and window[-1] != phrase[-1]
        and phrase[-1].startswith(window[-1])
    )


@lru_cache(maxsize=1)
def default_knowledge() -> Knowledge:
    return Knowledge.from_files()


def merchant_compact_names(knowledge: Knowledge) -> frozenset[str]:
    return frozenset(compact(alias) for merchant in knowledge.merchants for alias in merchant.aliases)
