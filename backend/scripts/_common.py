"""Shared helpers for the categorization scripts. They run without a database or .env."""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from decimal import Decimal  # noqa: E402

from app.services.categorization import categorize_cleaned  # noqa: E402
from app.services.categorization.cleaner import clean_transaction  # noqa: E402
from app.services.categorization.knowledge import Knowledge  # noqa: E402
from app.services.categorization.model import CategoryModel  # noqa: E402
from app.services.categorization.pipeline import CategoryPrediction  # noqa: E402

DEFAULT_THRESHOLD = Decimal("0.55")
GENERATED_DIR = BACKEND_ROOT / "data" / "generated"
BENCHMARK_DIR = PROJECT_ROOT / "docs" / "benchmarks"


def predict(
    merchant: str | None,
    narration: str,
    direction: str,
    *,
    knowledge: Knowledge,
    model: CategoryModel,
    threshold: Decimal = DEFAULT_THRESHOLD,
) -> CategoryPrediction:
    """The production pipeline with no user corrections, person tags or LLM."""
    cleaned = clean_transaction(merchant, narration, protected_tokens=knowledge.protected_tokens)
    return categorize_cleaned(
        cleaned, direction, knowledge=knowledge, model=model, threshold=threshold
    )
