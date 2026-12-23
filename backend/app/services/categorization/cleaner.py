"""Turn raw Indian bank, UPI and card narrations into a payee name, VPA slug and remark.

Examples of what it handles:
    UPI/DR/412345678901/SMART BAZAAR/YESB/smartbazaar.12@ybl/Payment
    UPI-SWIGGY-swiggy@icici-ICIC0000103-412345678901-Payment for order
    UPI/412345678901/dinner/rahul.s@okaxis/HDFC Bank
    TO TRANSFER-UPI/DR/412345678901/RAHUL SHARMA/SBIN/rahul.sharma@oksbi/rent--
    IMPS/P2A/412345678901/RAHULSHARMA/HDFC/rent
    NEFT-HDFCN52023111512345-ACME TECHNOLOGIES PVT LTD-SALARY NOV
    POS 412345XXXXXX1234 BLINKIT GURGAON
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.services.categorization.text import normalize_text

_VPA = re.compile(r"[a-z0-9][a-z0-9._]*@[a-z][a-z0-9]*", re.IGNORECASE)
_FIELD_SEPARATORS = re.compile(r"\s*(?:[/|\\*:;,]|--+|\s-\s|(?<=\S)-(?=\S))\s*")
_IFSC = re.compile(r"^[a-z]{4}0[a-z0-9]{6}$")
_MASKED = re.compile(r"^[0-9]*x{2,}[0-9x]*$")

CHANNELS: dict[str, str] = {
    "upi": "upi",
    "imps": "imps",
    "mmt": "imps",
    "neft": "neft",
    "rtgs": "rtgs",
    "pos": "pos",
    "ecom": "ecom",
    "vps": "card",
    "vin": "card",
    "pcd": "card",
    "ach": "ach",
    "nach": "ach",
    "ecs": "ach",
    "bil": "bill",
    "bbps": "bill",
    "billpay": "bill",
    "atw": "atm",
    "atm": "atm",
    "nwd": "atm",
    "eaw": "atm",
}
TRANSFER_CHANNELS = frozenset({"upi", "imps", "neft", "rtgs"})
MERCHANT_CHANNELS = frozenset({"pos", "ecom", "card", "ach", "bill"})

_NOISE_TOKENS = frozenset(
    {
        "dr", "cr", "d", "c", "p2a", "p2m", "p2p", "onl", "mb", "ib", "inb", "trf", "tfr",
        "transfer", "to", "by", "txn", "tran", "ref", "refno", "rrn", "utr", "no", "ac", "ft",
        "upiab", "pur", "purchase", "debit", "credit", "card", "visa", "rupay", "mastercard",
        "dc", "cc", "upiout", "upiin", "rev", "int", "out", "in", "mob", "mobile", "net",
        "banking", "netbanking", "chq", "clg",
    }
    | set(CHANNELS)
)
_BANK_CODES = frozenset(
    {
        "hdfc", "icic", "sbin", "utib", "yesb", "kkbk", "punb", "barb", "cnrb", "idib", "ioba",
        "ubin", "bkid", "mahb", "cbin", "fdrl", "indb", "idfb", "aubl", "ratn", "karb", "pytm",
        "airp", "jiop", "esfb", "ucba", "psib", "sibl", "tmbl", "ciub", "dlxb", "kvbl", "bdbl",
        "hsbc", "scbl", "citi", "dbss", "icici", "hdfcbank", "sbi", "axis", "kotak", "yes", "pnb",
        "bob", "canara", "idbi", "iob", "boi", "federal", "indusind", "idfc", "rbl", "ybl", "okaxis",
        "oksbi", "okhdfcbank", "okicici", "axl", "ibl", "apl",
    }
)
_LEGAL_SUFFIXES = frozenset({"pvt", "private", "ltd", "limited", "llp", "inc", "co", "plc"})
_GENERIC_REMARKS = frozenset(
    {
        "payment", "pay", "paid", "upi", "na", "n a", "none", "null", "sent", "received",
        "fund transfer", "collect", "collect request", "upi payment", "payment from phonepe",
        "sent using paytm upi", "paid via paytm", "pay to merchant", "paytm", "phonepe", "gpay",
        "google pay", "bhim", "payment for", "upi collect", "ok", "money transfer",
        "p2p transfer", "not provided", "no remarks", "remarks", "upi txn", "upi transaction",
        "transfer", "mobile banking", "net banking", "payment to", "upi intent", "qr payment",
        "paid via cred", "payment via cred", "paid via", "payment via",
    }
)
# Single words that usually are a remark, not a payee, when they appear as a field.
REMARK_HINTS = frozenset(
    {
        "dinner", "lunch", "breakfast", "food", "split", "party", "movie", "trip", "gift", "loan",
        "returned", "return", "fees", "fee", "tuition", "petrol", "rent", "maid", "cook", "milk",
        "groceries", "grocery", "snacks", "drinks", "cab", "auto", "ticket", "tickets", "bill",
        "electricity", "recharge", "emi", "salary", "advance", "deposit", "share", "dues",
        "birthday", "medicine", "self", "chai", "coffee", "order", "shopping", "vegetables",
        "fruits", "repay", "settlement", "contribution", "donation", "pg", "hostel", "books",
    }
)
_REMARK_FILLERS = frozenset(
    {
        "for", "the", "of", "my", "and", "to", "a", "house", "room", "flat", "part", "towards",
        "being", "monthly", "month", "this", "last", "share", "salary", "fees", "bill", "advance",
    }
)
_GENERIC_SLUGS = frozenset(
    {
        "paytmqr", "paytm", "bharatpe", "bharatpemerchant", "q", "gpay", "phonepe", "mab", "yespay",
        "upi", "merchant", "pay", "qr", "store", "payments", "payment", "pos", "ezetap", "pinelabs",
        "razorpay", "cashfree", "billdesk", "mswipe", "paytmqrcode", "upiqr", "bqr", "stq", "msq",
    }
)
_CITIES = frozenset(
    {
        "mumbai", "delhi", "new delhi", "bangalore", "bengaluru", "hyderabad", "chennai", "kolkata",
        "pune", "ahmedabad", "jaipur", "lucknow", "noida", "gurgaon", "gurugram", "ghaziabad",
        "thane", "navi mumbai", "indore", "bhopal", "nagpur", "surat", "vadodara", "chandigarh",
        "kochi", "cochin", "coimbatore", "mysore", "mysuru", "patna", "ranchi", "bhubaneswar",
        "visakhapatnam", "vijayawada", "madurai", "nashik", "goa", "panaji", "dehradun", "agra",
        "kanpur", "ludhiana", "amritsar", "in", "ind", "india", "mh", "ka", "dl", "tn", "ts", "hr",
        "up", "wb", "gj",
    }
)


@dataclass(frozen=True)
class CleanedNarration:
    raw: str
    name: str
    slug: str
    remark: str
    channel: str | None
    vpa_handle: str | None
    vpa_local: str | None

    @property
    def payee(self) -> str:
        """The best available name for the counterparty: the payee name, else the VPA slug."""
        return self.name or self.slug

    @property
    def display_name(self) -> str:
        payee = self.payee or (self.vpa_local or "")
        return payee.title()[:120]

    @property
    def counterparty_key(self) -> str | None:
        payee = " ".join(
            token for token in self.payee.split() if token not in _LEGAL_SUFFIXES
        ) or self.payee
        if payee:
            return payee[:120]
        if self.vpa_local:
            return normalize_text(self.vpa_local)[:120] or None
        return None

    @property
    def is_transfer_channel(self) -> bool:
        return self.channel in TRANSFER_CHANNELS

    @property
    def model_text(self) -> str:
        parts = [self.channel or "", self.name]
        if self.slug and self.slug != self.name:
            parts.append(self.slug)
        parts.append(self.remark)
        return " ".join(part for part in parts if part)


def _digit_count(token: str) -> int:
    return sum(character.isdigit() for character in token)


def _keep_token(token: str, protected: frozenset[str]) -> bool:
    if token in protected:
        return True
    if len(token) == 1:
        return False
    digits = _digit_count(token)
    if digits == 0:
        return not _MASKED.match(token)
    if digits == len(token) or digits >= 4 or _MASKED.match(token):
        return False
    # Mixed letters and digits ("s1ande12", "hdfcn52") are codes, unless short ("box8", "1mg").
    return not (digits >= 2 and len(token) >= 5)


def _clean_field(
    field: str, protected: frozenset[str]
) -> tuple[list[str], str | None]:
    """Return the meaningful tokens of a field and any channel found in it."""
    words = normalize_text(field).split()
    channel = None
    while words and words[0] in _NOISE_TOKENS:
        channel = channel or CHANNELS.get(words[0])
        words.pop(0)
    while words and words[-1] in _NOISE_TOKENS:
        words.pop()
    kept = [word for word in words if _keep_token(word, protected)]
    return kept, channel


def _slug_from_vpa(local_part: str) -> str:
    pieces = re.split(r"[._\-]+", local_part.casefold())
    words: list[str] = []
    for piece in pieces:
        letters = re.sub(r"\d+", "", piece)
        if len(letters) >= 2:
            words.append(letters)
    slug = " ".join(words)
    if not slug or slug.replace(" ", "") in _GENERIC_SLUGS or words[0] in _GENERIC_SLUGS:
        return ""
    return slug


def looks_like_remark(phrase: str) -> bool:
    """'for groceries', 'house rent', 'maid salary' are remarks, not payee names."""
    words = phrase.split()
    if not words:
        return False
    if words[0] in ("for", "towards", "being"):
        return True
    return all(word in REMARK_HINTS or word in _REMARK_FILLERS for word in words) and any(
        word in REMARK_HINTS for word in words
    )


def _similar(left: str, right: str) -> bool:
    left_compact, right_compact = left.replace(" ", ""), right.replace(" ", "")
    if not left_compact or not right_compact:
        return False
    if len(left_compact) >= 4 and len(right_compact) >= 4 and (
        left_compact in right_compact or right_compact in left_compact
    ):
        return True
    return SequenceMatcher(None, left_compact, right_compact).ratio() >= 0.6


def clean_narration(
    text: str | None, *, protected_tokens: frozenset[str] = frozenset()
) -> CleanedNarration:
    raw = text or ""
    vpas = _VPA.findall(raw)
    without_vpas = _VPA.sub(" / ", raw)
    vpa_local, vpa_handle = (vpas[0].split("@", 1) if vpas else (None, None))

    channel: str | None = None
    text_fields: list[str] = []
    for field in _FIELD_SEPARATORS.split(without_vpas):
        if not field.strip():
            continue
        normalized = normalize_text(field)
        compact_field = normalized.replace(" ", "")
        if not compact_field:
            continue
        if _IFSC.match(compact_field) or compact_field in _BANK_CODES or normalized.endswith(" bank"):
            continue
        words, field_channel = _clean_field(field, protected_tokens)
        channel = channel or field_channel
        if not words:
            continue
        if channel in MERCHANT_CHANNELS | {"atm"}:
            while len(words) > 1 and words[-1] in _CITIES:
                words.pop()
        phrase = " ".join(words)
        if phrase in _GENERIC_REMARKS:
            continue
        text_fields.append(phrase)

    slug = _slug_from_vpa(vpa_local) if vpa_local else ""
    name = ""
    if text_fields:
        similar = [field for field in text_fields if slug and _similar(field, slug)]
        if similar:
            name = similar[0]
        else:
            candidates = [field for field in text_fields if not looks_like_remark(field)]
            if candidates:
                name = candidates[0]
            elif not slug:
                name = text_fields[0]
    remark_parts = [field for field in text_fields if field != name]
    return CleanedNarration(
        raw=raw,
        name=name,
        slug=slug,
        remark=" ".join(remark_parts),
        channel=channel,
        vpa_handle=vpa_handle.casefold() if vpa_handle else None,
        vpa_local=vpa_local.casefold() if vpa_local else None,
    )


def clean_transaction(
    merchant: str | None,
    description: str | None,
    *,
    protected_tokens: frozenset[str] = frozenset(),
) -> CleanedNarration:
    """Clean a transaction whose merchant may be given separately from its narration."""
    narration = clean_narration(description, protected_tokens=protected_tokens)
    if not merchant or not merchant.strip():
        return narration
    merchant_part = clean_narration(merchant, protected_tokens=protected_tokens)
    name = merchant_part.payee or narration.name
    remark_parts = [
        part
        for part in (narration.name, narration.remark, merchant_part.remark)
        if part and part != name
    ]
    return CleanedNarration(
        raw=f"{merchant} | {description or ''}",
        name=name,
        slug=narration.slug if narration.slug != name else "",
        remark=" ".join(remark_parts),
        channel=narration.channel or merchant_part.channel,
        vpa_handle=narration.vpa_handle or merchant_part.vpa_handle,
        vpa_local=narration.vpa_local or merchant_part.vpa_local,
    )
