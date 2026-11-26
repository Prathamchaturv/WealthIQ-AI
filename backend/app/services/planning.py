import re
import statistics
import unicodedata
from collections import defaultdict
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import RecurringBill, Transaction
from app.schemas.planning import RecurringCandidate

_FREQUENCY_INTERVALS: tuple[tuple[str, int, int, int], ...] = (
    ("weekly", 6, 8, 7),
    ("monthly", 26, 35, 30),
    ("quarterly", 85, 100, 91),
    ("yearly", 350, 380, 365),
)


def _merchant_key(transaction: Transaction) -> str:
    raw = transaction.merchant or transaction.description
    normalized = unicodedata.normalize("NFKC", raw).casefold()
    normalized = re.sub(r"\d+", " ", normalized)
    return " ".join(re.sub(r"[^\w]+", " ", normalized).split())


def _similar_merchant(left: str, right: str) -> bool:
    return left == right or SequenceMatcher(None, left, right).ratio() >= 0.88


def _candidate_frequency(intervals: list[int]) -> tuple[str, int] | None:
    for frequency, lower, upper, typical in _FREQUENCY_INTERVALS:
        matching = [interval for interval in intervals if lower <= interval <= upper]
        if len(matching) >= 2 and len(matching) / len(intervals) >= 0.75:
            return frequency, round(statistics.median(matching)) or typical
    return None


def detect_recurring_transactions(
    db: Session, *, user_id: UUID
) -> list[RecurringCandidate]:
    today = datetime.now(timezone.utc).date()
    cutoff = today - timedelta(days=400)
    transactions = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(
                Transaction.user_id == user_id,
                Transaction.direction == "expense",
                Transaction.occurred_at >= datetime.combine(
                    cutoff, datetime.min.time(), timezone.utc
                ),
            )
            .order_by(Transaction.occurred_at.asc())
            .limit(5000)
        )
    )
    grouped: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    representatives: dict[str, list[str]] = defaultdict(list)
    for transaction in transactions:
        merchant_key = _merchant_key(transaction)
        if merchant_key:
            representative = next(
                (
                    value
                    for value in representatives[transaction.currency]
                    if _similar_merchant(value, merchant_key)
                ),
                None,
            )
            if representative is None:
                representative = merchant_key
                representatives[transaction.currency].append(representative)
            grouped[(representative, transaction.currency)].append(transaction)

    existing_bills = {
        (
            " ".join(re.sub(r"[^\w]+", " ", bill.name.casefold()).split()),
            bill.currency,
        )
        for bill in db.scalars(
            select(RecurringBill).where(
                RecurringBill.user_id == user_id,
                RecurringBill.is_active.is_(True),
            )
        )
    }

    candidates: list[RecurringCandidate] = []
    for (merchant_key, currency), merchant_transactions in grouped.items():
        by_amount: list[list[Transaction]] = []
        for transaction in sorted(merchant_transactions, key=lambda item: item.amount):
            cluster = next(
                (
                    values
                    for values in by_amount
                    if abs(transaction.amount - statistics.median(
                        [item.amount for item in values]
                    ))
                    <= max(
                        Decimal("1.00"),
                        Decimal("0.15")
                        * Decimal(str(statistics.median([item.amount for item in values]))),
                    )
                ),
                None,
            )
            if cluster is None:
                by_amount.append([transaction])
            else:
                cluster.append(transaction)
        for cluster in by_amount:
            if len(cluster) < 3:
                continue
            dated = sorted(
                {transaction.id: transaction for transaction in cluster}.values(),
                key=lambda transaction: transaction.occurred_at,
            )
            dates = [transaction.occurred_at.date() for transaction in dated]
            intervals = [(right - left).days for left, right in zip(dates, dates[1:])]
            frequency_match = _candidate_frequency(intervals)
            if frequency_match is None:
                continue
            frequency, interval_days = frequency_match
            merchant = dated[-1].merchant or dated[-1].description
            bill_key = (
                " ".join(re.sub(r"[^\w]+", " ", merchant.casefold()).split()),
                currency,
            )
            if (merchant_key, currency) in existing_bills or bill_key in existing_bills:
                continue
            amounts = [transaction.amount for transaction in cluster]
            amount = Decimal(str(statistics.median(amounts))).quantize(Decimal("0.01"))
            frequency_ranges = {
                name: (lower, upper)
                for name, lower, upper, _ in _FREQUENCY_INTERVALS
            }
            lower, upper = frequency_ranges[frequency]
            matching_intervals = sum(
                1
                for interval in intervals
                if lower <= interval <= upper
            )
            confidence = min(
                Decimal("0.95"),
                Decimal("0.60")
                + Decimal(matching_intervals) / Decimal(len(intervals)) * Decimal("0.30"),
            ).quantize(Decimal("0.01"))
            category_counts: dict[tuple[UUID, str], int] = defaultdict(int)
            for transaction in cluster:
                if transaction.category is not None:
                    category_counts[
                        (transaction.category.id, transaction.category.name)
                    ] += 1
            category_id, category_name = (
                max(category_counts, key=category_counts.get)
                if category_counts
                else (None, None)
            )
            candidates.append(
                RecurringCandidate(
                    merchant=merchant,
                    amount=amount,
                    currency=currency,
                    frequency=frequency,
                    next_due_date=dates[-1] + timedelta(days=interval_days),
                    occurrence_count=len(cluster),
                    confidence=confidence,
                    category_id=category_id,
                    category_name=category_name,
                )
            )
    return sorted(
        candidates,
        key=lambda candidate: (-candidate.occurrence_count, candidate.merchant.casefold()),
    )


def advance_due_date(due_date: date, frequency: str, today: date) -> date:
    if frequency == "weekly":
        next_date = due_date + timedelta(days=7)
        while next_date <= today:
            next_date += timedelta(days=7)
        return next_date

    months = {"monthly": 1, "quarterly": 3, "yearly": 12}[frequency]
    month_index = due_date.year * 12 + due_date.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    next_date = date(
        year,
        month,
        min(due_date.day, monthrange(year, month)[1]),
    )
    while next_date <= today:
        month_index = next_date.year * 12 + next_date.month - 1 + months
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        day = min(next_date.day, monthrange(year, month)[1])
        next_date = date(year, month, day)
    return next_date
