"""Turn your own bank statement CSV into a labelling sheet for the real-data benchmark.

1. Export a statement from your bank as CSV.
2. Run (from the project root):
       .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\export_labelling_sheet.py statement.csv --sample 200
3. Open the output CSV and fill the true_category column for each row, using exactly one of
   the category names printed by this script. Leave a row blank to skip it.
4. Score it:
       .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\benchmark_categorizer.py --real labelling_sheet.csv

The sheet stays on your computer. It contains your narrations and amounts, so do not commit
it to git or share it.
"""

import argparse
import csv
import io
import random
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from _common import predict

from app.services.categorization.categories import CATEGORY_TYPES
from app.services.categorization.knowledge import default_knowledge
from app.services.categorization.model import base_model

HEADER_HINTS = {
    "narration": ("narration", "description", "particulars", "remarks", "transaction details", "details", "transaction remarks"),
    "date": ("txn date", "transaction date", "date", "value date", "posting date"),
    "debit": ("withdrawal amt", "withdrawal amount", "withdrawal", "debit amount", "debit", "dr amount", "dr"),
    "credit": ("deposit amt", "deposit amount", "deposit", "credit amount", "credit", "cr amount", "cr"),
    "amount": ("amount", "transaction amount", "amount inr"),
    "type": ("dr/cr", "cr/dr", "type", "transaction type", "debit/credit"),
}


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"Could not decode {path}; save it as UTF-8 CSV and try again.")


def _norm(value: str) -> str:
    return " ".join(re.sub(r"[^a-z/ ]+", " ", value.casefold()).split())


def _find_columns(header: list[str], overrides: dict[str, str | None]) -> dict[str, int]:
    normalized = [_norm(cell) for cell in header]
    columns: dict[str, int] = {}
    for role, hints in HEADER_HINTS.items():
        override = overrides.get(role)
        if override:
            if _norm(override) not in normalized:
                raise SystemExit(f"Column '{override}' not found. Columns: {header}")
            columns[role] = normalized.index(_norm(override))
            continue
        for hint in hints:
            if hint in normalized and normalized.index(hint) not in columns.values():
                columns[role] = normalized.index(hint)
                break
    return columns


def _money(value: str) -> Decimal | None:
    cleaned = re.sub(r"[^0-9.\-()]", "", value or "")
    negative = cleaned.startswith("(") and cleaned.endswith(")") or cleaned.startswith("-")
    cleaned = cleaned.strip("()-")
    if not cleaned:
        return None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None
    return -amount if negative else amount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("statement", type=Path)
    parser.add_argument("--out", type=Path, default=Path("labelling_sheet.csv"))
    parser.add_argument("--sample", type=int, default=0, help="randomly pick this many rows (0 = all)")
    parser.add_argument("--seed", type=int, default=1)
    for role in HEADER_HINTS:
        parser.add_argument(f"--{role}-col", dest=role, help=f"header of the {role} column, if not detected")
    args = parser.parse_args()

    text = _read_text(args.statement)
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|") if text.strip() else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    overrides = {role: getattr(args, role) for role in HEADER_HINTS}
    header_index = next(
        (
            index
            for index, row in enumerate(rows[:60])
            if {"narration", "date"} <= _find_columns(row, overrides).keys()
        ),
        None,
    )
    if header_index is None:
        raise SystemExit("Could not find a header row with date and narration columns. Use --narration-col and --date-col.")
    columns = _find_columns(rows[header_index], overrides)
    if "amount" not in columns and not ({"debit", "credit"} & columns.keys()):
        raise SystemExit("Could not find amount, debit or credit columns. Use --amount-col or --debit-col/--credit-col.")

    records = []
    for row in rows[header_index + 1 :]:
        if len(row) <= columns["narration"] or not row[columns["narration"]].strip():
            continue
        get = lambda role: row[columns[role]] if role in columns and columns[role] < len(row) else ""  # noqa: E731
        debit, credit = _money(get("debit")), _money(get("credit"))
        if debit:
            direction, amount = "expense", abs(debit)
        elif credit:
            direction, amount = "income", abs(credit)
        else:
            amount = _money(get("amount"))
            if not amount:
                continue
            kind = _norm(get("type"))
            if kind in ("dr", "debit", "d"):
                direction = "expense"
            elif kind in ("cr", "credit", "c"):
                direction = "income"
            else:
                direction = "expense" if amount < 0 else "income"
            amount = abs(amount)
        records.append((get("date").strip(), row[columns["narration"]].strip(), direction, amount))

    if args.sample and len(records) > args.sample:
        records = random.Random(args.seed).sample(records, args.sample)

    knowledge, model = default_knowledge(), base_model()
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["row_id", "date", "narration", "direction", "amount", "predicted_category", "predicted_source", "confidence", "needs_review", "reason", "true_category", "notes"])
        for row_id, (date, narration, direction, amount) in enumerate(records, start=1):
            prediction = predict(None, narration, direction, knowledge=knowledge, model=model)
            writer.writerow([row_id, date, narration, direction, f"{amount:.2f}", prediction.name, prediction.source, prediction.confidence, "yes" if prediction.needs_review else "no", prediction.reason, "", ""])

    sys.stdout.write(
        f"Wrote {len(records)} rows to {args.out}.\n"
        "Fill true_category with one of:\n  " + "\n  ".join(CATEGORY_TYPES) + "\n"
        "Then run benchmark_categorizer.py --real on the file. Keep the sheet private.\n"
    )


if __name__ == "__main__":
    main()
