"""Generate realistic, noisy Indian bank and UPI narrations for training and benchmarking.

All data produced here is synthetic. It is generated from the merchant dictionary, the
local-shop words and the name lists, so accuracy measured on it is not evidence of
accuracy on real statements.
"""

import random
import string
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.services.categorization.categories import FRIENDS_AND_FAMILY
from app.services.categorization.knowledge import Knowledge, Merchant

BANK_CODES = ("HDFC", "ICIC", "SBIN", "UTIB", "YESB", "KKBK", "PUNB", "BARB", "CNRB", "IDIB", "PYTM", "AIRP")
BANK_NAMES = (
    "HDFC Bank", "ICICI Bank", "State Bank Of India", "Axis Bank", "Kotak Mahindra Bank",
    "Yes Bank", "Paytm Payments Bank", "Punjab National Bank",
)
PERSON_HANDLES = ("ybl", "okaxis", "oksbi", "okhdfcbank", "okicici", "paytm", "ibl", "axl", "apl", "upi")
MERCHANT_HANDLES = ("ybl", "axl", "icici", "hdfcbank", "axisbank", "yesbank", "paytm", "ibl", "kotak")
CITIES = ("MUMBAI", "DELHI", "BANGALORE", "PUNE", "HYDERABAD", "CHENNAI", "GURGAON", "NOIDA", "KOLKATA", "IN")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

MERCHANT_REMARKS = ("", "", "", "UPI", "Payment", "Pay", "order", "Payment for order", "Paid via CRED", "Collect request", "NA")
CATEGORY_REMARKS: dict[str, tuple[str, ...]] = {
    "Utilities": ("bill payment", "recharge", "postpaid bill", "electricity bill", ""),
    "Subscriptions": ("monthly plan", "subscription", "autopay", ""),
    "Education": ("course fee", "fees", "subscription", ""),
    "Investments": ("SIP", "mutual fund", "lumpsum", ""),
    "Transfers": ("card payment", "bill payment", "add money", ""),
    "Travel": ("booking", "ticket", ""),
    "Healthcare": ("medicines", "consultation", "lab test", ""),
}
# (remark, category) for transfers to individuals; Friends & Family dominates.
PERSON_REMARKS: tuple[tuple[str, str], ...] = (
    ("", FRIENDS_AND_FAMILY), ("", FRIENDS_AND_FAMILY), ("", FRIENDS_AND_FAMILY), ("UPI", FRIENDS_AND_FAMILY),
    ("dinner", FRIENDS_AND_FAMILY), ("lunch", FRIENDS_AND_FAMILY), ("split", FRIENDS_AND_FAMILY),
    ("trip", FRIENDS_AND_FAMILY), ("movie", FRIENDS_AND_FAMILY), ("gift", FRIENDS_AND_FAMILY),
    ("loan", FRIENDS_AND_FAMILY), ("returned", FRIENDS_AND_FAMILY), ("party", FRIENDS_AND_FAMILY),
    ("petrol share", FRIENDS_AND_FAMILY), ("for groceries", FRIENDS_AND_FAMILY), ("birthday", FRIENDS_AND_FAMILY),
    ("rent", "Housing"), ("house rent", "Housing"), ("room rent", "Housing"), ("pg rent", "Housing"),
    ("maid salary", "Housing"), ("cook", "Housing"),
    ("tuition fees", "Education"), ("tuition", "Education"),
)
COMPANY_WORDS = ("Technologies", "Infotech", "Solutions", "Systems", "Software", "Consulting", "Pharma", "Industries", "Labs", "Analytics")
OTHER_NARRATIONS: tuple[tuple[str, str], ...] = (
    ("ATW-{card}-S1{code}-{city}", "expense"),
    ("NWD-{card}-{code}-{city}", "expense"),
    ("ATM WDL/{ref}/{city}", "expense"),
    ("SMS CHARGES QTR {month}", "expense"),
    ("ANNUAL FEE DEBIT CARD {ref}", "expense"),
    ("GST ON CHARGES {ref}", "expense"),
    ("MIN BAL CHARGES {month}", "expense"),
    ("CHQ BOUNCE CHGS {ref}", "expense"),
    ("REFUND/{merchant}/{ref}", "income"),
    ("CASHBACK {merchant} {ref}", "income"),
    ("REVERSAL UPI/{ref}", "income"),
)


@dataclass(frozen=True)
class SyntheticRow:
    narration: str
    merchant: str | None
    direction: str
    category: str
    entity_type: str
    entity: str
    template: str


@dataclass(frozen=True)
class Payee:
    name: str
    vpa: str
    remark: str


def _ref(rng: random.Random, digits: int = 12) -> str:
    return str(rng.randint(10 ** (digits - 1), 10**digits - 1))


def _ifsc(rng: random.Random) -> str:
    return rng.choice(BANK_CODES) + "0" + "".join(rng.choices(string.ascii_uppercase + string.digits, k=6))


def _card(rng: random.Random) -> str:
    return f"{rng.randint(400000, 559999)}XXXXXX{rng.randint(1000, 9999)}"


def _upi_dir(direction: str) -> str:
    return "DR" if direction == "expense" else "CR"


# --- narration templates: (rng, payee, direction) -> narration ----------------------
def _sbi_upi(rng, p, d):
    return f"UPI/{_upi_dir(d)}/{_ref(rng)}/{p.name}/{rng.choice(BANK_CODES)}/{p.vpa}/{p.remark or 'UPI'}"


def _sbi_transfer(rng, p, d):
    prefix = "TO TRANSFER" if d == "expense" else "BY TRANSFER"
    return f"{prefix}-UPI/{_upi_dir(d)}/{_ref(rng)}/{p.name}/{rng.choice(BANK_CODES)}/{p.vpa}/{p.remark or 'UPI'}--"


def _hdfc_upi(rng, p, d):
    return f"UPI-{p.name}-{p.vpa}-{_ifsc(rng)}-{_ref(rng)}-{p.remark or 'UPI'}"


def _icici_upi(rng, p, d):
    return f"UPI/{_ref(rng)}/{p.remark or 'Payment'}/{p.vpa}/{rng.choice(BANK_NAMES)}"


def _axis_upi(rng, p, d):
    kind = rng.choice(("P2M", "P2A"))
    return f"UPI/{kind}/{_ref(rng)}/{p.name}/{p.remark or 'UPI'}/{rng.choice(BANK_NAMES)}"


def _kotak_upi(rng, p, d):
    return f"UPI/{p.name}/{_ref(rng)}/{p.remark or 'UPI'}"


def _imps(rng, p, d):
    if rng.random() < 0.5:
        return f"IMPS/P2A/{_ref(rng)}/{p.name}/{rng.choice(BANK_CODES)}/{p.remark or 'IMPS'}"
    return f"MMT/IMPS/{_ref(rng)}/{p.remark or 'IMPS'}/{p.name}/{rng.choice(BANK_CODES)}"


def _neft(rng, p, d):
    if rng.random() < 0.5:
        return f"NEFT-{rng.choice(BANK_CODES)}N{_ref(rng, 14)}-{p.name}-{p.remark or 'NEFT'}"
    return f"NEFT/{_ref(rng, 10)}/{p.name}/{p.remark or ''}".rstrip("/")


def _pos(rng, p, d):
    if rng.random() < 0.6:
        return f"POS {_card(rng)} {p.name} {rng.choice(CITIES)}"
    return f"POS/{p.name}/{rng.choice(CITIES)}/{_ref(rng, 10)}"


def _ecom(rng, p, d):
    prefix = rng.choice(("ECOM PUR", "VPS", "PCD", "VIN"))
    return f"{prefix}/{p.name}/{_ref(rng, 10)}"


def _ach(rng, p, d):
    if rng.random() < 0.5:
        return f"ACH/{'D' if d == 'expense' else 'C'}/{p.name}/{_ref(rng, 12)}"
    return f"NACH-{'DR' if d == 'expense' else 'CR'}-{p.name}-{_ref(rng, 10)}"


def _bill(rng, p, d):
    if rng.random() < 0.5:
        return f"BIL/ONL/{_ref(rng, 9)}/{p.name}/{_ref(rng, 10)}"
    return f"BBPS/{p.name}/{_ref(rng, 10)}"


def _plain(rng, p, d):
    if not p.remark or rng.random() < 0.5:
        return p.name
    return f"{p.name} - {p.remark}"


Template = Callable[[random.Random, Payee, str], str]
UPI_TEMPLATES: tuple[Template, ...] = (_sbi_upi, _sbi_transfer, _hdfc_upi, _axis_upi, _kotak_upi)
FAMILIES: dict[str, tuple[Template, ...]] = {
    "upi": UPI_TEMPLATES,
    "upi_vpa_only": (_icici_upi,),
    "imps": (_imps,),
    "neft": (_neft,),
    "pos": (_pos,),
    "ecom": (_ecom,),
    "ach": (_ach,),
    "bill": (_bill,),
    "plain": (_plain,),
}
CATEGORY_CHANNELS: dict[str, dict[str, float]] = {
    "Utilities": {"bill": 0.4, "upi": 0.4, "plain": 0.2},
    "Subscriptions": {"ecom": 0.45, "upi": 0.3, "plain": 0.25},
    "Education": {"upi": 0.5, "ecom": 0.2, "neft": 0.15, "plain": 0.15},
    "Investments": {"ach": 0.45, "upi": 0.25, "neft": 0.15, "plain": 0.15},
    "Transfers": {"upi": 0.4, "neft": 0.2, "bill": 0.2, "plain": 0.2},
    "Salary": {"neft": 0.7, "imps": 0.15, "plain": 0.15},
    "Freelance Income": {"neft": 0.5, "upi": 0.2, "plain": 0.3},
}
DEFAULT_CHANNELS = {"upi": 0.5, "upi_vpa_only": 0.05, "pos": 0.2, "ecom": 0.1, "plain": 0.15}
SHOP_CHANNELS = {"upi": 0.7, "pos": 0.15, "plain": 0.15}
PERSON_CHANNELS = {"upi": 0.6, "upi_vpa_only": 0.1, "imps": 0.2, "neft": 0.05, "plain": 0.05}


def _weighted(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()), k=1)[0]


def _noisy_case(rng: random.Random, value: str) -> str:
    roll = rng.random()
    if roll < 0.65:
        return value.upper()
    if roll < 0.8:
        return value.lower()
    return value


def _maybe_truncate(rng: random.Random, value: str) -> str:
    if len(value) > 10 and rng.random() < 0.2:
        return value[: rng.randint(8, len(value) - 1)].rstrip()
    return value


def _slug(value: str) -> str:
    return "".join(character for character in value.lower() if character.isalnum())


def _merchant_vpa(rng: random.Random, name: str) -> str:
    roll = rng.random()
    slug = _slug(name)[:20] or "merchant"
    if roll < 0.35:
        return f"{slug}@{rng.choice(MERCHANT_HANDLES)}"
    if roll < 0.55:
        return f"{slug}.{rng.randint(10, 99999)}@{rng.choice(MERCHANT_HANDLES)}"
    if roll < 0.8:
        return f"paytmqr{_ref(rng, 13)}@paytm"
    if roll < 0.9:
        return f"q{_ref(rng, 9)}@ybl"
    return f"bharatpe.{_ref(rng, 10)}@yesbankltd"


def _person_vpa(rng: random.Random, first: str, last: str | None) -> str:
    roll = rng.random()
    handle = rng.choice(PERSON_HANDLES)
    if roll < 0.4:
        return f"{rng.choice('6789')}{_ref(rng, 9)}@{handle}"
    if roll < 0.65 and last:
        return f"{first}.{last}@{handle}"
    if roll < 0.85:
        return f"{first}{last or ''}{rng.randint(1, 999)}@{handle}"
    return f"{first[:1]}{(last or first)[:1]}.{rng.randint(10, 99)}@{handle}"


def _render(
    rng: random.Random, channels: dict[str, float], payee: Payee, direction: str
) -> tuple[str, str]:
    family = _weighted(rng, channels)
    template = rng.choice(FAMILIES[family])
    return _noisy_case(rng, template(rng, payee, direction)), family


def brand_rows(rng: random.Random, merchant: Merchant, count: int) -> list[SyntheticRow]:
    rows: list[SyntheticRow] = []
    channels = CATEGORY_CHANNELS.get(merchant.category, DEFAULT_CHANNELS)
    for _ in range(count):
        alias = merchant.aliases[0] if rng.random() < 0.5 else rng.choice(merchant.aliases)
        name = _maybe_truncate(rng, alias)
        if merchant.direction == "income":
            direction = "income"
        elif merchant.direction == "both" and rng.random() < 0.2:
            direction = "income"
        else:
            direction = "expense"
        if merchant.category == "Salary":
            remark = rng.choice((f"SALARY {rng.choice(MONTHS)}", f"SAL {rng.choice(MONTHS)} 2026", "SALARY", ""))
        elif merchant.category == "Freelance Income":
            remark = rng.choice(("INWARD REMITTANCE", f"INVOICE {rng.randint(100, 999)}", "payout", ""))
        elif merchant.category == "Investments" and direction == "income":
            remark = rng.choice(("redemption", "dividend", "payout"))
        else:
            remark = rng.choice(MERCHANT_REMARKS + CATEGORY_REMARKS.get(merchant.category, ()))
        payee = Payee(name, _merchant_vpa(rng, alias), remark)
        if rng.random() < 0.1:
            rows.append(
                SyntheticRow(remark or rng.choice(("Order", "Payment", "Purchase")), _noisy_case(rng, name),
                             direction, merchant.category, "brand", merchant.name, "merchant_field")
            )
            continue
        narration, family = _render(rng, channels, payee, direction)
        rows.append(SyntheticRow(narration, None, direction, merchant.category, "brand", merchant.name, family))
    return rows


def shop_rows(
    rng: random.Random, knowledge: Knowledge, prefixes: Sequence[str], count: int
) -> list[SyntheticRow]:
    rows: list[SyntheticRow] = []
    categories = [category for category in knowledge.expense_terms if knowledge.expense_terms[category]]
    for _ in range(count):
        category = rng.choice(categories)
        term = rng.choice(knowledge.expense_terms[category])
        prefix = rng.choice(prefixes)
        suffix = rng.choice(knowledge.shop_suffixes)
        shop = " ".join(part for part in (prefix, term.title(), suffix) if part)
        payee = Payee(_maybe_truncate(rng, shop), _merchant_vpa(rng, shop), rng.choice(MERCHANT_REMARKS))
        narration, family = _render(rng, SHOP_CHANNELS, payee, "expense")
        rows.append(SyntheticRow(narration, None, "expense", category, "local_shop", shop, family))
    return rows


def person_rows(
    rng: random.Random, first_names: Sequence[str], surnames: Sequence[str], count: int
) -> list[SyntheticRow]:
    rows: list[SyntheticRow] = []
    for _ in range(count):
        first = rng.choice(first_names)
        last = rng.choice(surnames) if rng.random() < 0.75 else None
        style = rng.random()
        if last and style < 0.1:
            name = f"{first} {last[0]}"
        elif last and style < 0.2:
            name = f"{first}{last}"
        else:
            name = f"{first} {last}" if last else first
        remark, category = rng.choice(PERSON_REMARKS)
        direction = "income" if rng.random() < 0.3 and category == FRIENDS_AND_FAMILY else "expense"
        payee = Payee(name.title(), _person_vpa(rng, first, last), remark)
        narration, family = _render(rng, PERSON_CHANNELS, payee, direction)
        rows.append(SyntheticRow(narration, None, direction, category, "person", name, family))
    return rows


def income_keyword_rows(
    rng: random.Random, prefixes: Sequence[str], count: int
) -> list[SyntheticRow]:
    """Unknown employers and clients identified only by remarks such as 'SALARY'."""
    rows: list[SyntheticRow] = []
    for _ in range(count):
        company = f"{rng.choice(prefixes)} {rng.choice(COMPANY_WORDS)} Pvt Ltd"
        if rng.random() < 0.6:
            category, remark = "Salary", rng.choice((f"SALARY {rng.choice(MONTHS)}", f"SAL {rng.choice(MONTHS)}", "SALARY CREDIT"))
        else:
            category, remark = "Freelance Income", rng.choice(("INVOICE 1042", "CONSULTING FEE", "PROFESSIONAL FEES", "PROJECT PAYMENT"))
        payee = Payee(company, _merchant_vpa(rng, company), remark)
        narration, family = _render(rng, {"neft": 0.7, "imps": 0.2, "plain": 0.1}, payee, "income")
        rows.append(SyntheticRow(narration, None, "income", category, "income_keyword", company, family))
    return rows


def other_rows(rng: random.Random, merchants: Sequence[Merchant], count: int) -> list[SyntheticRow]:
    rows: list[SyntheticRow] = []
    for _ in range(count):
        pattern, direction = rng.choice(OTHER_NARRATIONS)
        narration = pattern.format(
            card=_card(rng), code="".join(rng.choices(string.ascii_uppercase, k=4)) + str(rng.randint(10, 99)),
            city=rng.choice(CITIES), ref=_ref(rng, 10), month=rng.choice(MONTHS),
            merchant=rng.choice(merchants).name.upper() if merchants else "MERCHANT",
        )
        rows.append(SyntheticRow(_noisy_case(rng, narration), None, direction, "Other", "other", pattern, "bank_charge"))
    return rows


def generate_dataset(
    knowledge: Knowledge,
    *,
    seed: int,
    merchants: Sequence[Merchant] | None = None,
    shop_prefixes: Sequence[str] | None = None,
    first_names: Sequence[str] | None = None,
    surnames: Sequence[str] | None = None,
    rows_per_brand: int = 12,
    shop_count: int = 2500,
    person_count: int = 3000,
    income_keyword_count: int = 600,
    other_count: int = 300,
) -> list[SyntheticRow]:
    rng = random.Random(seed)
    merchants = list(merchants if merchants is not None else knowledge.merchants)
    shop_prefixes = list(shop_prefixes if shop_prefixes is not None else knowledge.shop_prefixes)
    first_names = sorted(first_names if first_names is not None else knowledge.first_names)
    surnames = sorted(surnames if surnames is not None else knowledge.surnames)
    rows: list[SyntheticRow] = []
    for merchant in merchants:
        rows.extend(brand_rows(rng, merchant, rows_per_brand))
    if shop_count and shop_prefixes:
        rows.extend(shop_rows(rng, knowledge, shop_prefixes, shop_count))
    if person_count and first_names:
        rows.extend(person_rows(rng, first_names, surnames, person_count))
    if income_keyword_count and shop_prefixes:
        rows.extend(income_keyword_rows(rng, shop_prefixes, income_keyword_count))
    if other_count:
        rows.extend(other_rows(rng, merchants, other_count))
    rng.shuffle(rows)
    return rows
