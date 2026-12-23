"""Benchmark the layered categorizer against the old method.

Generated-data benchmark (default)
    Splits the merchant dictionary, shop-name prefixes and person names into training and
    held-out sets. The dictionary, the name lists and the model are built from the training
    part only, then every method is scored on narrations of:
      * known merchants    - merchants that were in training, fresh narrations
      * unseen big brands  - merchants removed from the dictionary and training data
      * unseen local shops - shop names built from held-out prefixes
      * unseen people      - transfers to held-out first names and surnames
      * other              - unseen employers (salary/freelance remarks) and bank charges
    These rows come from the same generator as the training data, so results are an upper
    bound and are not evidence of accuracy on real statements.

Real-data benchmark (--real)
    Scores a labelling sheet made with export_labelling_sheet.py after you fill in the
    true_category column. Uses the full production dictionary and model.

Usage (from the project root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\benchmark_categorizer.py
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\benchmark_categorizer.py --real my_labels.csv
"""

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from _common import BENCHMARK_DIR, DEFAULT_THRESHOLD, predict

from app.services.categorization.categories import CATEGORY_TYPES
from app.services.categorization.cleaner import clean_transaction
from app.services.categorization.knowledge import Knowledge, Merchant, default_knowledge
from app.services.categorization.model import CategoryModel, base_model, training_texts
from app.services.categorization.synthetic import (
    SyntheticRow,
    brand_rows,
    generate_dataset,
    income_keyword_rows,
    other_rows,
    person_rows,
    shop_rows,
)
from scripts.legacy_categorizer import legacy_predict

SWEEP_THRESHOLDS = (Decimal("0.40"), Decimal("0.55"), Decimal("0.70"), Decimal("0.85"))
SEGMENTS = ("known_merchants", "unseen_big_brands", "unseen_local_shops", "unseen_people", "other")


@dataclass
class Score:
    n: int = 0
    correct: int = 0
    auto: int = 0
    auto_correct: int = 0
    model_only_correct: int = 0
    legacy_correct: int = 0
    legacy_fallback: int = 0
    sources: Counter = field(default_factory=Counter)
    errors: Counter = field(default_factory=Counter)
    confidences: list[tuple[Decimal, bool]] = field(default_factory=list)

    def as_dict(self) -> dict:
        def share(value: int, total: int) -> float | None:
            return round(value / total, 4) if total else None

        return {
            "rows": self.n,
            "new_accuracy_all_rows": share(self.correct, self.n),
            "auto_categorized_share": share(self.auto, self.n),
            "sent_to_review_share": share(self.n - self.auto, self.n),
            "new_accuracy_auto_categorized": share(self.auto_correct, self.auto),
            "model_only_accuracy": share(self.model_only_correct, self.n),
            "old_method_accuracy": share(self.legacy_correct, self.n),
            "old_method_fell_back_to_other_share": share(self.legacy_fallback, self.n),
            "decided_by": dict(self.sources.most_common()),
            "threshold_sweep": [
                {
                    "threshold": str(threshold),
                    "auto_categorized_share": share(
                        sum(confidence >= threshold for confidence, _ in self.confidences), self.n
                    ),
                    "accuracy_when_auto": share(
                        sum(ok for confidence, ok in self.confidences if confidence >= threshold),
                        sum(confidence >= threshold for confidence, _ in self.confidences),
                    ),
                }
                for threshold in SWEEP_THRESHOLDS
            ],
            "top_errors": [
                {"expected": expected, "predicted": predicted, "count": count}
                for (expected, predicted), count in self.errors.most_common(8)
            ],
        }


def _split(values: list, rng: random.Random, held_share: float) -> tuple[list, list]:
    values = list(values)
    rng.shuffle(values)
    held = max(1, round(len(values) * held_share))
    return values[held:], values[:held]


def score_rows(
    rows: list[tuple[str | None, str, str, str]],
    *,
    knowledge: Knowledge,
    model: CategoryModel,
    threshold: Decimal,
) -> Score:
    score = Score()
    for merchant, narration, direction, expected in rows:
        prediction = predict(merchant, narration, direction, knowledge=knowledge, model=model, threshold=threshold)
        score.n += 1
        score.sources[prediction.source] += 1
        is_correct = prediction.name == expected
        score.correct += is_correct
        score.confidences.append((prediction.confidence, is_correct))
        if not prediction.needs_review:
            score.auto += 1
            score.auto_correct += is_correct
        if not is_correct:
            score.errors[(expected, prediction.name)] += 1
        cleaned = clean_transaction(merchant, narration, protected_tokens=knowledge.protected_tokens)
        model_guess = model.predict(cleaned.model_text, direction)
        score.model_only_correct += bool(model_guess and model_guess.category == expected)
        legacy_category, _, legacy_source = legacy_predict(merchant, narration, direction)
        score.legacy_correct += legacy_category == expected
        score.legacy_fallback += legacy_source == "fallback"
    return score


def _as_rows(rows: list[SyntheticRow]) -> list[tuple[str | None, str, str, str]]:
    return [(row.merchant, row.narration, row.direction, row.category) for row in rows]


def generated_benchmark(seed: int, threshold: Decimal) -> dict:
    knowledge = default_knowledge()
    rng = random.Random(seed)
    by_group: dict[str, list[Merchant]] = defaultdict(list)
    for merchant in knowledge.merchants:
        by_group[merchant.group].append(merchant)
    train_merchants: list[Merchant] = []
    held_merchants: list[Merchant] = []
    for group in sorted(by_group):
        train, held = _split(by_group[group], rng, 0.2)
        train_merchants += train
        held_merchants += held
    train_prefixes, held_prefixes = _split(sorted(knowledge.shop_prefixes), rng, 0.3)
    train_first, held_first = _split(sorted(knowledge.first_names), rng, 0.3)
    train_last, held_last = _split(sorted(knowledge.surnames), rng, 0.3)

    train_knowledge = knowledge.restricted(
        merchants=train_merchants,
        first_names=train_first,
        surnames=train_last,
        shop_prefixes=train_prefixes,
    )
    training_rows = generate_dataset(
        train_knowledge,
        seed=seed,
        merchants=train_merchants,
        shop_prefixes=train_prefixes,
        first_names=train_first,
        surnames=train_last,
    )
    model = CategoryModel.train(*training_texts(training_rows, train_knowledge))

    test_rng = random.Random(seed + 1000)
    segments: dict[str, list[SyntheticRow]] = {
        "known_merchants": [row for merchant in train_merchants for row in brand_rows(test_rng, merchant, 3)],
        "unseen_big_brands": [row for merchant in held_merchants for row in brand_rows(test_rng, merchant, 10)],
        "unseen_local_shops": shop_rows(test_rng, train_knowledge, held_prefixes, 1500),
        "unseen_people": person_rows(test_rng, held_first, held_last, 1500),
        "other": income_keyword_rows(test_rng, held_prefixes, 300) + other_rows(test_rng, held_merchants, 200),
    }
    results = {
        name: score_rows(_as_rows(rows), knowledge=train_knowledge, model=model, threshold=threshold).as_dict()
        for name, rows in segments.items()
    }
    return {
        "data": "generated (synthetic) - not real transactions",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": seed,
        "review_threshold": str(threshold),
        "training_rows": len(training_rows),
        "held_out": {
            "merchants": len(held_merchants),
            "merchants_in_training": len(train_merchants),
            "shop_name_prefixes": len(held_prefixes),
            "first_names": len(held_first),
            "surnames": len(held_last),
        },
        "segments": results,
        "caveat": (
            "Test narrations come from the same generator and templates as the training data. "
            "Treat these numbers as an upper bound; only labelled real statements show real accuracy."
        ),
    }


def real_benchmark(path: Path, threshold: Decimal) -> dict:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows: list[tuple[str | None, str, str, str]] = []
        skipped = Counter()
        for row in reader:
            expected = (row.get("true_category") or "").strip()
            narration = (row.get("narration") or "").strip()
            direction = (row.get("direction") or "").strip().lower()
            if not expected:
                skipped["no true_category"] += 1
                continue
            if expected not in CATEGORY_TYPES:
                skipped[f"unknown category '{expected}'"] += 1
                continue
            if direction not in ("income", "expense") or not narration:
                skipped["missing narration or direction"] += 1
                continue
            rows.append(((row.get("merchant") or "").strip() or None, narration, direction, expected))
    score = score_rows(rows, knowledge=default_knowledge(), model=base_model(), threshold=threshold)
    result = {
        "data": f"real labelled rows from {path.name}",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "review_threshold": str(threshold),
        "skipped_rows": dict(skipped),
        "result": score.as_dict(),
    }
    if score.n < 30:
        result["warning"] = f"Only {score.n} labelled rows: too few for a reliable accuracy figure."
    return result


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def markdown_generated(report: dict) -> str:
    lines = [
        "# Categorizer benchmark - generated data",
        "",
        f"**Data:** {report['data']}. Generated {report['generated_at']}, seed {report['seed']}, "
        f"review threshold {report['review_threshold']}.",
        "",
        f"Training rows: {report['training_rows']}. Held out from the dictionary, name lists and "
        f"training data: {report['held_out']['merchants']} merchants, "
        f"{report['held_out']['shop_name_prefixes']} shop-name prefixes, "
        f"{report['held_out']['first_names']} first names and {report['held_out']['surnames']} surnames.",
        "",
        "| Segment | Rows | New: accuracy (all rows) | Auto-categorized | Sent to review | New: accuracy when auto | Model only | Old method |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in SEGMENTS:
        result = report["segments"][name]
        lines.append(
            f"| {name.replace('_', ' ')} | {result['rows']} | {_percent(result['new_accuracy_all_rows'])} | "
            f"{_percent(result['auto_categorized_share'])} | {_percent(result['sent_to_review_share'])} | "
            f"{_percent(result['new_accuracy_auto_categorized'])} | {_percent(result['model_only_accuracy'])} | "
            f"{_percent(result['old_method_accuracy'])} |"
        )
    lines += [
        "",
        "*Accuracy (all rows)* counts the top guess even for rows sent to review. "
        "*Accuracy when auto* is measured only on rows that were categorized without review.",
        "",
        "## Review threshold trade-off (auto-categorized share / accuracy when auto)",
        "",
        "| Segment | " + " | ".join(str(t) for t in SWEEP_THRESHOLDS) + " |",
        "|---|" + "---:|" * len(SWEEP_THRESHOLDS),
        *[
            f"| {name.replace('_', ' ')} | "
            + " | ".join(
                f"{_percent(item['auto_categorized_share'])} / {_percent(item['accuracy_when_auto'])}"
                for item in report["segments"][name]["threshold_sweep"]
            )
            + " |"
            for name in SEGMENTS
        ],
        "",
        f"**Caveat:** {report['caveat']}",
        "",
    ]
    return "\n".join(lines)


def markdown_real(report: dict) -> str:
    result = report["result"]
    lines = [
        "# Categorizer benchmark - real labelled data",
        "",
        f"**Data:** {report['data']}. Generated {report['generated_at']}, review threshold {report['review_threshold']}.",
        "",
        "| Rows | New: accuracy (all rows) | Auto-categorized | Sent to review | New: accuracy when auto | Old method |",
        "|---:|---:|---:|---:|---:|---:|",
        f"| {result['rows']} | {_percent(result['new_accuracy_all_rows'])} | {_percent(result['auto_categorized_share'])} | "
        f"{_percent(result['sent_to_review_share'])} | {_percent(result['new_accuracy_auto_categorized'])} | "
        f"{_percent(result['old_method_accuracy'])} |",
        "",
    ]
    if report.get("warning"):
        lines += [f"**Warning:** {report['warning']}", ""]
    if report["skipped_rows"]:
        lines += ["Skipped rows: " + ", ".join(f"{reason}: {count}" for reason, count in report["skipped_rows"].items()), ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--threshold", type=Decimal, default=DEFAULT_THRESHOLD)
    parser.add_argument("--real", type=Path, help="labelled CSV from export_labelling_sheet.py")
    parser.add_argument("--out", type=Path, default=BENCHMARK_DIR)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    if args.real:
        report = real_benchmark(args.real, args.threshold)
        name, text = "categorizer_real", markdown_real(report)
    else:
        report = generated_benchmark(args.seed, args.threshold)
        name, text = "categorizer_generated", markdown_generated(report)
    (args.out / f"{name}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (args.out / f"{name}.md").write_text(text, encoding="utf-8")
    sys.stdout.write(text + f"\nWrote {args.out / (name + '.json')} and .md\n")


if __name__ == "__main__":
    main()
