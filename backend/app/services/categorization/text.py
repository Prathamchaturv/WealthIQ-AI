import re
import unicodedata

_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize_text(value: str) -> str:
    """Lowercase, fold Unicode, turn '&' into a space and keep only letters and digits."""
    value = unicodedata.normalize("NFKC", value).casefold().replace("&", " ")
    return " ".join(_NON_WORD.sub(" ", value).split())


def compact(value: str) -> str:
    return normalize_text(value).replace(" ", "")


def tokens(value: str) -> list[str]:
    return normalize_text(value).split()


def contains_phrase(haystack: list[str], phrase: tuple[str, ...]) -> bool:
    """True when the phrase's tokens appear contiguously in the haystack tokens."""
    size = len(phrase)
    if size == 0 or size > len(haystack):
        return False
    return any(tuple(haystack[index : index + size]) == phrase for index in range(len(haystack) - size + 1))
