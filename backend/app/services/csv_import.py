import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from app.schemas.finance import CSVRowIssue
from app.services.finance import transaction_fingerprint

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 5000
MAX_CSV_COLUMNS = 100
MAX_CELL_LENGTH = 1000
DATE_ORDERS = ("auto", "day_first", "month_first", "iso")
CURRENCY_SYMBOLS = "₹$€£¥"


class CSVInputError(ValueError):
    pass


@dataclass(frozen=True)
class CSVDataRow:
    row_number: int
    values: dict[str, str]
    has_extra_columns: bool = False
    has_oversized_value: bool = False


@dataclass(frozen=True)
class CSVDocument:
    columns: list[str]
    rows: list[CSVDataRow]
    delimiter: str


@dataclass(frozen=True)
class CSVMapping:
    date_column: str
    description_column: str
    amount_column: str | None
    account_id: UUID
    type_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    merchant_column: str | None = None
    category_column: str | None = None
    notes_column: str | None = None
    recurring_column: str | None = None
    date_order: Literal["auto", "day_first", "month_first", "iso"] = "auto"


@dataclass(frozen=True)
class ParsedImportRow:
    row_number: int
    occurred_at: datetime
    description: str
    merchant: str | None
    amount: Decimal
    direction: str
    category: str | None
    notes: str | None
    is_recurring: bool
    fingerprint: str
    values: dict[str, str]


@dataclass
class CSVParseResult:
    parsed_rows: list[ParsedImportRow]
    invalid_rows: list[CSVRowIssue]


def read_csv_document(content: bytes) -> CSVDocument:
    if not content:
        raise CSVInputError("The uploaded CSV is empty.")
    if len(content) > MAX_CSV_BYTES:
        raise CSVInputError("CSV files must be 5 MB or smaller.")

    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = content.decode("utf-16")
        except UnicodeDecodeError:
            raise CSVInputError("The CSV encoding is not supported. Save it as UTF-8.") from None
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = content.decode("cp1252")
            except UnicodeDecodeError:
                raise CSVInputError("The CSV encoding is not supported. Save it as UTF-8.") from None
    if not text.strip():
        raise CSVInputError("The uploaded CSV contains no data.")

    sample = text[:8192]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = max((",", ";", "\t", "|"), key=sample.count)

    reader = csv.reader(
        io.StringIO(text, newline=""),
        delimiter=delimiter,
        quotechar='"',
        doublequote=True,
        strict=True,
    )
    try:
        raw_headers = next(reader, None)
    except csv.Error as error:
        raise CSVInputError(f"Unable to read CSV headers: {error}") from None
    if not raw_headers:
        raise CSVInputError("The CSV must include a header row.")
    if len(raw_headers) > MAX_CSV_COLUMNS:
        raise CSVInputError(f"CSV files may contain at most {MAX_CSV_COLUMNS} columns.")

    columns = [header.strip() for header in raw_headers]
    if any(not header for header in columns):
        raise CSVInputError("Every CSV column must have a header.")
    if len({header.casefold() for header in columns}) != len(columns):
        raise CSVInputError("CSV column headers must be unique.")

    rows: list[CSVDataRow] = []
    try:
        for row_number, raw_values in enumerate(reader, start=2):
            if not any(value.strip() for value in raw_values):
                continue
            if len(rows) >= MAX_CSV_ROWS:
                raise CSVInputError(f"CSV files may contain at most {MAX_CSV_ROWS} data rows.")
            has_extra_columns = len(raw_values) > len(columns)
            has_oversized_value = any(len(value) > MAX_CELL_LENGTH for value in raw_values)
            values = {
                header: raw_values[index][:MAX_CELL_LENGTH]
                if index < len(raw_values)
                else ""
                for index, header in enumerate(columns)
            }
            rows.append(
                CSVDataRow(
                    row_number=row_number,
                    values=values,
                    has_extra_columns=has_extra_columns,
                    has_oversized_value=has_oversized_value,
                )
            )
    except csv.Error as error:
        raise CSVInputError(f"Unable to read CSV rows: {error}") from None

    return CSVDocument(columns=columns, rows=rows, delimiter=delimiter)


def _column_value(row: CSVDataRow, column: str | None) -> str:
    return row.values.get(column or "", "").strip()


def _parse_date(value: str, date_order: str) -> datetime:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Date is required.")

    iso_value = normalized.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso_value)
        return (
            parsed.replace(tzinfo=timezone.utc)
            if parsed.tzinfo is None
            else parsed.astimezone(timezone.utc)
        )
    except ValueError:
        pass

    common_formats = [
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%d %b %Y",
        "%b %d, %Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d/%m/%y",
        "%m/%d/%y",
    ]
    if date_order == "day_first":
        common_formats = [
            pattern for pattern in common_formats
            if pattern.startswith("%d") or pattern.startswith("%Y") or pattern.startswith("%b")
        ]
    elif date_order == "month_first":
        common_formats = [
            pattern for pattern in common_formats
            if pattern.startswith("%m") or pattern.startswith("%Y") or pattern.startswith("%b")
        ]
    elif date_order == "iso":
        common_formats = ["%Y/%m/%d"]
    else:
        parts = re.split(r"[/.-]", normalized)
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit():
            first, second = int(parts[0]), int(parts[1])
            if first <= 12 < second:
                common_formats = [
                    pattern for pattern in common_formats
                    if pattern.startswith("%m") or pattern.startswith("%Y")
                ]
            else:
                common_formats = [
                    pattern for pattern in common_formats
                    if pattern.startswith("%d") or pattern.startswith("%Y") or pattern.startswith("%b")
                ]

    for pattern in common_formats:
        try:
            return datetime.strptime(normalized, pattern).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError("Date format is not recognized. Choose a matching date order.")


def _parse_amount(value: str) -> tuple[Decimal, int]:
    normalized = value.strip().replace("\u2212", "-").replace("\u00a0", "")
    if not normalized:
        raise ValueError("Amount is required.")
    is_parenthesized = normalized.startswith("(") and normalized.endswith(")")
    if is_parenthesized:
        normalized = normalized[1:-1]
    for symbol in CURRENCY_SYMBOLS:
        normalized = normalized.replace(symbol, "")
    normalized = re.sub(r"\b(?:INR|USD|EUR|GBP|JPY|CAD|AUD)\b", "", normalized, flags=re.I)
    normalized = normalized.replace(" ", "").replace("'", "")

    if "," in normalized and "." in normalized:
        if normalized.rfind(",") > normalized.rfind("."):
            normalized = normalized.replace(".", "").replace(",", ".")
        else:
            normalized = normalized.replace(",", "")
    elif "," in normalized:
        parts = normalized.rsplit(",", 1)
        if len(parts[1]) in (1, 2):
            normalized = parts[0].replace(",", "") + "." + parts[1]
        else:
            normalized = normalized.replace(",", "")

    try:
        amount = Decimal(normalized)
    except InvalidOperation:
        raise ValueError("Amount is not a valid number.") from None
    if not amount.is_finite():
        raise ValueError("Amount must be finite.")
    if is_parenthesized:
        amount = -abs(amount)
    sign = -1 if amount < 0 else 1
    if abs(amount) >= Decimal("1000000000000"):
        raise ValueError("Amount exceeds the supported account transaction limit.")
    try:
        rounded = abs(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError("Amount must fit within 12 digits and 2 decimal places.") from None
    if rounded == 0:
        raise ValueError("Amount must be greater than zero.")
    return rounded, sign


def _parse_direction(value: str) -> str:
    normalized = value.strip().casefold()
    if normalized in {"income", "credit", "deposit", "cr", "in"}:
        return "income"
    if normalized in {"expense", "debit", "withdrawal", "payment", "dr", "out"}:
        return "expense"
    raise ValueError("Transaction type must be income/credit or expense/debit.")


def _parse_recurring(value: str) -> bool:
    normalized = value.strip().casefold()
    if not normalized:
        return False
    if normalized in {"yes", "true", "1", "y", "recurring"}:
        return True
    if normalized in {"no", "false", "0", "n", "one-time", "one time"}:
        return False
    raise ValueError("Recurring value must be yes/no or true/false.")


def validate_csv_mapping(document: CSVDocument, mapping: CSVMapping) -> None:
    if mapping.date_order not in DATE_ORDERS:
        raise CSVInputError("Choose a supported date format.")
    selected_columns = [
        mapping.date_column,
        mapping.description_column,
        mapping.amount_column,
        mapping.type_column,
        mapping.debit_column,
        mapping.credit_column,
        mapping.merchant_column,
        mapping.category_column,
        mapping.notes_column,
        mapping.recurring_column,
    ]
    missing = [column for column in selected_columns if column and column not in document.columns]
    if missing:
        raise CSVInputError("One or more mapped columns are not present in the uploaded CSV.")
    required = (mapping.date_column, mapping.description_column)
    if any(not column for column in required):
        raise CSVInputError("Date and description columns must be mapped.")
    if not mapping.amount_column and not (mapping.debit_column or mapping.credit_column):
        raise CSVInputError("Map an amount column or at least one debit/credit column.")
    if mapping.amount_column and (mapping.debit_column or mapping.credit_column):
        raise CSVInputError("Use either one amount column or separate debit/credit columns.")


def parse_mapped_rows(document: CSVDocument, mapping: CSVMapping) -> CSVParseResult:
    validate_csv_mapping(document, mapping)
    parsed_rows: list[ParsedImportRow] = []
    invalid_rows: list[CSVRowIssue] = []

    for row in document.rows:
        if row.has_extra_columns:
            invalid_rows.append(
                CSVRowIssue(
                    row_number=row.row_number,
                    reason="Row contains more values than the header columns.",
                    values=row.values,
                )
            )
            continue
        if row.has_oversized_value:
            invalid_rows.append(
                CSVRowIssue(
                    row_number=row.row_number,
                    reason=f"Row contains a value longer than {MAX_CELL_LENGTH} characters.",
                    values=row.values,
                )
            )
            continue
        try:
            occurred_at = _parse_date(
                _column_value(row, mapping.date_column), mapping.date_order
            )
            description = _column_value(row, mapping.description_column)
            if not description:
                raise ValueError("Description is required.")
            if len(description) > 160:
                raise ValueError("Description must be 160 characters or fewer.")

            debit_value = _column_value(row, mapping.debit_column)
            credit_value = _column_value(row, mapping.credit_column)
            if mapping.debit_column or mapping.credit_column:
                if debit_value and credit_value:
                    raise ValueError("A row cannot contain both debit and credit amounts.")
                raw_amount = debit_value or credit_value
                if not raw_amount:
                    raise ValueError("Debit or credit amount is required.")
                amount, _ = _parse_amount(raw_amount)
                implied_direction = "expense" if debit_value else "income"
            else:
                amount, amount_sign = _parse_amount(
                    _column_value(row, mapping.amount_column)
                )
                implied_direction = "expense" if amount_sign < 0 else "income"
            raw_type = _column_value(row, mapping.type_column)
            direction = _parse_direction(raw_type) if raw_type else implied_direction
            if raw_type and (mapping.debit_column or mapping.credit_column):
                if direction != implied_direction:
                    raise ValueError("Transaction type conflicts with the mapped debit/credit column.")
            merchant = _column_value(row, mapping.merchant_column) or None
            category = _column_value(row, mapping.category_column) or None
            notes = _column_value(row, mapping.notes_column) or None
            recurring = _parse_recurring(
                _column_value(row, mapping.recurring_column)
            )
            if merchant and len(merchant) > 120:
                raise ValueError("Merchant must be 120 characters or fewer.")
            if category and len(category) > 80:
                raise ValueError("Category must be 80 characters or fewer.")
            if notes and len(notes) > 1000:
                raise ValueError("Notes must be 1000 characters or fewer.")

            fingerprint = transaction_fingerprint(
                account_id=mapping.account_id,
                occurred_at=occurred_at,
                amount=amount,
                direction=direction,
                description=description,
                merchant=merchant,
            )
            parsed_rows.append(
                ParsedImportRow(
                    row_number=row.row_number,
                    occurred_at=occurred_at,
                    description=description,
                    merchant=merchant,
                    amount=amount,
                    direction=direction,
                    category=category,
                    notes=notes,
                    is_recurring=recurring,
                    fingerprint=fingerprint,
                    values=row.values,
                )
            )
        except ValueError as error:
            invalid_rows.append(
                CSVRowIssue(
                    row_number=row.row_number,
                    reason=str(error),
                    values=row.values,
                )
            )

    return CSVParseResult(parsed_rows=parsed_rows, invalid_rows=invalid_rows)
