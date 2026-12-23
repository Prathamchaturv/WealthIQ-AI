"""Write the synthetic training narrations to a CSV for inspection.

Usage (from the project root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\generate_training_data.py

The rows are exactly what the production model trains on (same generator and seed).
All rows are generated, not real transactions.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

from _common import GENERATED_DIR

from app.services.categorization.knowledge import default_knowledge
from app.services.categorization.model import TRAINING_SEED
from app.services.categorization.synthetic import generate_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=TRAINING_SEED)
    parser.add_argument("--out", type=Path, default=GENERATED_DIR / "narrations.csv")
    args = parser.parse_args()

    rows = generate_dataset(default_knowledge(), seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["narration", "merchant", "direction", "category", "entity_type", "entity", "template"])
        for row in rows:
            writer.writerow([row.narration, row.merchant or "", row.direction, row.category, row.entity_type, row.entity, row.template])

    print(f"Wrote {len(rows)} generated rows to {args.out}")
    for category, count in sorted(Counter(row.category for row in rows).items()):
        print(f"  {category:18} {count}")


if __name__ == "__main__":
    main()
