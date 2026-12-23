"""Measured accuracy from the user's own checks, and helpers for the review queue."""

import json
import math
from collections import Counter
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CategorizationFeedback, Transaction, UserCategory

# Sources that are the categorizer's own guess. Manual choices, demo data and
# rows from before Phase 1 are not predictions, so checking them measures nothing.
PREDICTED_SOURCES = frozenset(
    {
        "correction",
        "person_tag",
        "dictionary",
        "keyword",
        "local_shop",
        "person_rule",
        "model",
        "llm",
        "fallback",
        "rule",
    }
)
REMEMBERED_CONFIDENCE = Decimal("0.9700")
CONFIDENCE_BANDS = (
    (Decimal("0"), Decimal("0.55")),
    (Decimal("0.55"), Decimal("0.70")),
    (Decimal("0.70"), Decimal("0.85")),
    (Decimal("0.85"), Decimal("1.0001")),
)
LOW_SAMPLE = 30
_BENCHMARK_DIR = Path(__file__).resolve().parents[4] / "docs" / "benchmarks"


def record_feedback(
    db: Session, transaction: Transaction, *, chosen_category: str, context: str
) -> bool:
    """Save the current guess and the user's choice. Call before changing the transaction."""
    if transaction.categorization_source not in PREDICTED_SOURCES:
        return False
    db.add(
        CategorizationFeedback(
            user_id=transaction.user_id,
            transaction_id=transaction.id,
            context=context,
            predicted_category=transaction.category.name if transaction.category else None,
            predicted_source=transaction.categorization_source,
            predicted_confidence=transaction.categorization_confidence,
            was_needs_review=bool(transaction.needs_review),
            chosen_category=chosen_category,
            counterparty_key=transaction.counterparty_key,
        )
    )
    return True


def apply_to_group(
    db: Session, *, user_id: UUID, transaction: Transaction, category: UserCategory
) -> int:
    """Give every other waiting transaction from the same payee the user's category."""
    if not transaction.counterparty_key:
        return 0
    name = transaction.counterparty_key.title()
    updated = 0
    for other in db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.id != transaction.id,
            Transaction.counterparty_key == transaction.counterparty_key,
            Transaction.direction == transaction.direction,
            Transaction.needs_review.is_(True),
        )
    ):
        other.category_id = category.id
        other.categorization_source = "correction"
        other.categorization_confidence = REMEMBERED_CONFIDENCE
        other.categorization_reason = (
            f"You categorized '{name}' as {category.name} in the review queue."
        )[:200]
        other.needs_review = False
        updated += 1
    return updated


def wilson_interval(correct: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion; honest even for small samples."""
    if total == 0:
        return None
    p = correct / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return round(max(0.0, centre - margin), 4), round(min(1.0, centre + margin), 4)


def _rate(correct: int, total: int) -> dict:
    interval = wilson_interval(correct, total)
    return {
        "checked": total,
        "agreed": correct,
        "rate": round(correct / total, 4) if total else None,
        "interval_low": interval[0] if interval else None,
        "interval_high": interval[1] if interval else None,
        "low_sample": total < LOW_SAMPLE,
    }


def _band_label(low: Decimal, high: Decimal) -> str:
    upper = min(high, Decimal("1"))
    return f"{int(low * 100)}–{int(upper * 100)}%"


def _load_benchmark(name: str) -> dict | None:
    path = _BENCHMARK_DIR / f"categorizer_{name}.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    keys = {
        "rows": "rows",
        "accuracy": "new_accuracy_all_rows",
        "auto_categorized_share": "auto_categorized_share",
        "review_share": "sent_to_review_share",
        "accuracy_when_auto": "new_accuracy_auto_categorized",
        "old_method_accuracy": "old_method_accuracy",
    }
    segments = report.get("segments") or ({"all": report["result"]} if "result" in report else {})
    # Aggregates only: the per-row errors in the real report can contain narrations.
    return {
        "generated_at": report.get("generated_at"),
        "threshold": report.get("review_threshold"),
        "warning": report.get("warning"),
        "segments": {
            segment: {name: values.get(key) for name, key in keys.items()}
            for segment, values in segments.items()
        },
    }


GENERATED_TRANSACTION_SOURCES = ("demo", "demo_seed", "setu_sandbox")


def accuracy_report(db: Session, *, user_id: UUID) -> dict:
    """Everything shown on the AI Accuracy page, computed from this user's rows only."""
    source_counts = dict(
        db.execute(
            select(Transaction.categorization_source, func.count())
            .where(Transaction.user_id == user_id)
            .group_by(Transaction.categorization_source)
        ).all()
    )
    review_count = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.user_id == user_id, Transaction.needs_review.is_(True))
    ) or 0
    total = sum(source_counts.values())
    predicted = sum(count for source, count in source_counts.items() if source in PREDICTED_SOURCES)

    rows = db.execute(
        select(
            CategorizationFeedback.context,
            CategorizationFeedback.predicted_category,
            CategorizationFeedback.predicted_source,
            CategorizationFeedback.predicted_confidence,
            CategorizationFeedback.chosen_category,
        )
        .where(CategorizationFeedback.user_id == user_id)
        .order_by(CategorizationFeedback.created_at.desc())
        .limit(5000)
    ).all()
    by_context: dict[str, list[int]] = {}
    by_source: dict[str, list[int]] = {}
    by_band = [[0, 0] for _ in CONFIDENCE_BANDS]
    confusions: Counter = Counter()
    for context, guess, source, confidence, chosen in rows:
        agreed = int(guess == chosen)
        for bucket in (by_context.setdefault(context, [0, 0]), by_source.setdefault(source, [0, 0])):
            bucket[0] += agreed
            bucket[1] += 1
        if confidence is not None:
            for index, (low, high) in enumerate(CONFIDENCE_BANDS):
                if low <= confidence < high:
                    by_band[index][0] += agreed
                    by_band[index][1] += 1
                    break
        if not agreed:
            confusions[(guess or "None", chosen)] += 1

    # Checks made on demo or sandbox transactions measure the categorizer on generated
    # narrations, not on the user's real statements, so they are counted and labelled.
    generated_checks = db.scalar(
        select(func.count())
        .select_from(CategorizationFeedback)
        .join(Transaction, Transaction.id == CategorizationFeedback.transaction_id)
        .where(
            CategorizationFeedback.user_id == user_id,
            Transaction.user_id == user_id,
            Transaction.source.in_(GENERATED_TRANSACTION_SOURCES),
        )
    ) or 0

    return {
        "checks_total": len(rows),
        "checks_on_generated_data": generated_checks,
        "coverage": {
            "total_transactions": total,
            "predicted": predicted,
            "manual": source_counts.get("manual", 0),
            "other": total - predicted - source_counts.get("manual", 0),
            "needs_review": review_count,
            "auto_categorized": max(0, predicted - review_count),
            "by_source": [
                {"source": source, "count": count}
                for source, count in sorted(source_counts.items(), key=lambda item: -item[1])
            ],
        },
        "spot_check": _rate(*by_context.get("spot_check", [0, 0])),
        "review": _rate(*by_context.get("review", [0, 0])),
        "edits": _rate(*by_context.get("edit", [0, 0])),
        "by_source": [
            {"source": source, **_rate(correct, count)}
            for source, (correct, count) in sorted(by_source.items(), key=lambda item: -item[1][1])
        ],
        "by_confidence": [
            {"band": _band_label(low, high), **_rate(correct, count)}
            for (low, high), (correct, count) in zip(CONFIDENCE_BANDS, by_band)
        ],
        "confusions": [
            {"predicted": guess, "chosen": chosen, "count": count}
            for (guess, chosen), count in confusions.most_common(6)
        ],
        "benchmarks": {
            "generated": _load_benchmark("generated"),
            "real": _load_benchmark("real"),
        },
    }
